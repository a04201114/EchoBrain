"""Blocking TLS mail adapters. Only called via asyncio.to_thread."""

import imaplib
import re
import select
import smtplib
import socket
import ssl
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import formatdate, make_msgid
from html.parser import HTMLParser
from io import BufferedReader
from time import monotonic, time


class PlainText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.text = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "blockquote", "head"):
            self.hidden += 1
        if tag in ("br", "div", "p", "li"):
            self.text.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "blockquote", "head"):
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden:
            self.text.append(data)


def parse(raw, cfg):
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    if (
        len(msg.get_all("From", [])) != 1
        or len(msg.get_all("Subject", [])) > 1
        or "X-EchoBrain-Dot" in msg
    ):
        return None
    sender = msg["From"]
    if (
        sender.defects
        or len(sender.addresses) != 1
        or sender.addresses[0].addr_spec.casefold() != cfg.target.casefold()
    ):
        return None
    subject = " ".join(str(msg.get("Subject", "")).split())
    if not cfg.subject_optional and not re.sub(r"^(re:\s*)+", "", subject, flags=re.I).startswith(
        cfg.subject
    ):
        return None
    part = msg.get_body(preferencelist=("plain", "html"))
    if not part:
        return None
    body = part.get_content()
    if part.get_content_type() == "text/html":
        parser = PlainText()
        parser.feed(body)
        body = "".join(parser.text)
    body = re.split(r"(?im)^(?:>+|On .+ wrote:|-- $|-+Original Message-+)", body)[0]
    body = "\n".join(line.strip() for line in body.splitlines() if line.strip())
    if not body:
        return None
    ids = msg.get_all("Message-ID", [])
    mid = str(ids[0]).strip() if len(ids) == 1 else ""
    if (
        not re.fullmatch(r"<[^<>\s@]+@[^<>\s@]+>", mid)
        or not mid.isascii()
        or not mid.isprintable()
        or len(mid) > 250
    ):
        mid = None
    date = getattr(msg.get("Date"), "datetime", None)
    return mid, subject, body, int(date.timestamp() if date else time())


def send(cfg, body, reply=None):
    if not body.strip() or len(body) > 4000:
        raise ValueError
    msg = EmailMessage()
    msg["From"] = cfg.address
    msg["To"] = cfg.target
    subject = reply[0] if reply else cfg.subject
    if reply and not subject.casefold().startswith("re:"):
        subject = "Re: " + subject
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain=cfg.address.split("@")[1])
    msg["X-EchoBrain-Dot"] = "outgoing"
    msg["Date"] = formatdate(localtime=False)
    if reply and reply[1]:
        msg["In-Reply-To"] = reply[1]
        msg["References"] = reply[1]
    msg.set_content(body)
    with smtplib.SMTP_SSL(cfg.smtp, 465, context=ssl.create_default_context(), timeout=12) as smtp:
        smtp.login(cfg.address, cfg.password)
        smtp.send_message(msg, from_addr=cfg.address, to_addrs=[cfg.target])
    return subject, str(msg["Message-ID"])


class Inbox:
    """One read-only connection for catch-up and the subsequent IDLE command."""

    def __init__(self, cfg, stop):
        self.cfg = cfg
        self.stop = stop
        self.box = None

    def connect(self):
        self.box = box = imaplib.IMAP4_SSL(
            self.cfg.imap, 993, ssl_context=ssl.create_default_context(), timeout=12
        )
        box.login(self.cfg.address, self.cfg.password)
        if box.select("INBOX", readonly=True)[0] != "OK":
            raise OSError
        self.validity = box.response("UIDVALIDITY")[1][0].decode("ascii")
        if not self.validity.isdecimal():
            raise ValueError
        box.response("EXISTS")  # Discard the initial mailbox count only.

    def close(self):
        if self.box is not None:
            try:
                self.box.logout()
            except Exception:
                self.box.shutdown()

    def interrupt(self):
        # Wake a worker blocked on a partial server response during shutdown.
        if self.box is not None:
            self.box.socket().shutdown(socket.SHUT_RDWR)

    def receive(self, cursor):
        if self.box is None:
            self.connect()
        last = cursor.get(self.validity, 0)
        status, data = self.box.uid(
            "SEARCH",
            None,
            "UID",
            f"{last + 1}:*",
            "FROM",
            f'"{self.cfg.target}"',
            "SMALLER",
            "1048576",
        )
        if status != "OK":
            raise OSError
        ids = sorted(int(x) for x in data[0].split() if x.isdigit() and int(x) > last)
        batch = ids[:20]
        entries = []
        for uid in batch:
            if self.stop.is_set():
                raise InterruptedError
            status, parts = self.box.uid("FETCH", str(uid), "(BODY.PEEK[]<0.1048576>)")
            if status != "OK" or not any(isinstance(item, tuple) for item in parts):
                raise OSError
            for item in parts:
                if not isinstance(item, tuple):
                    continue
                try:
                    parsed = parse(item[1], self.cfg)
                except (ValueError, LookupError, TypeError, OverflowError, OSError):
                    continue
                if parsed:
                    entries.append((f"{self.validity}:{uid}", *parsed))
        return entries, ({self.validity: batch[-1]} if batch else cursor), len(ids) > len(batch)

    def idle(self, duration=240):
        """Use the public wire I/O methods on Python 3.12/3.13 (no IMAP4.idle).

        Never interleave other commands with IDLE. Rescan on any notification
        and periodically reconnect even if a server stops sending updates.
        """
        box = self.box
        if "IDLE" not in box.capabilities:
            return False
        if box.response("EXISTS")[1][0] is not None:
            return True  # A change arrived while fetching the last batch.
        sock = box.socket()
        box.send(b"EB1 IDLE\r\n")
        changed = self.idle_response(b"+") or self.buffered_notification(sock)
        deadline = monotonic() + duration
        while not changed and not self.stop.is_set():
            left = deadline - monotonic()
            if left <= 0 or sock.pending() or select.select([sock], [], [], min(left, 0.5))[0]:
                break
        box.send(b"DONE\r\n")
        self.idle_response(b"EB1 OK")
        return True

    def buffered_notification(self, sock):
        # IMAP4.readline can read past the continuation into its Python buffer,
        # invisible to both TLS pending() and select(). Probe once without
        # consuming a partial line or making a timed-out makefile unusable.
        reader = getattr(self.box, "file", None)
        if not isinstance(reader, BufferedReader):
            return False
        timeout = sock.gettimeout()
        try:
            sock.settimeout(0)
            return bool(reader.peek(1))
        except (BlockingIOError, ssl.SSLWantReadError, ssl.SSLWantWriteError):
            return False
        finally:
            sock.settimeout(timeout)

    def idle_response(self, expected):
        """Bound each handshake even if the server streams unsolicited updates."""
        deadline = monotonic() + 12
        changed = False
        while monotonic() < deadline:
            line = self.box.readline().rstrip(b"\r\n").upper()
            if line == expected or line.startswith(expected + b" "):
                return changed
            if not line.startswith(b"* ") or line.startswith(b"* BYE"):
                raise OSError
            changed = True
        raise TimeoutError
