"""Blocking TLS mail adapters. Only called via asyncio.to_thread."""

import imaplib
import re
import smtplib
import ssl
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import formatdate, make_msgid
from html.parser import HTMLParser
from time import time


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
    if len(msg.get_all("From", [])) != 1 or len(msg.get_all("Subject", [])) != 1:
        return None
    sender = msg["From"]
    if (
        sender.defects
        or len(sender.addresses) != 1
        or sender.addresses[0].addr_spec.casefold() != cfg.target.casefold()
    ):
        return None
    subject = " ".join(str(msg["Subject"]).split())
    if not re.sub(r"^(re:\s*)+", "", subject, flags=re.I).startswith(cfg.subject):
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
    mid = str(msg.get("Message-ID", "")).strip()
    if not re.fullmatch(r"<[^<>\s@]+@[^<>\s@]+>", mid) or not mid.isascii() or len(mid) > 250:
        mid = None
    date = getattr(msg.get("Date"), "datetime", None)
    return mid, subject[:190], body, int(date.timestamp() if date else time())


def send(cfg, body, reply=None):
    if not body.strip() or len(body) > 4000:
        raise ValueError
    msg = EmailMessage()
    msg["From"] = cfg.address
    msg["To"] = cfg.target
    msg["Subject"] = ("Re: " + reply[0]) if reply else cfg.subject
    msg["Message-ID"] = make_msgid(domain=cfg.address.split("@")[1])
    msg["Date"] = formatdate(localtime=False)
    if reply and reply[1]:
        msg["In-Reply-To"] = reply[1]
        msg["References"] = reply[1]
    msg.set_content(body)
    with smtplib.SMTP_SSL(cfg.smtp, 465, context=ssl.create_default_context(), timeout=12) as smtp:
        smtp.login(cfg.address, cfg.password)
        smtp.send_message(msg, from_addr=cfg.address, to_addrs=[cfg.target])


def receive(cfg, cursor):
    with imaplib.IMAP4_SSL(
        cfg.imap, 993, ssl_context=ssl.create_default_context(), timeout=12
    ) as box:
        box.login(cfg.address, cfg.password)
        if box.select("INBOX", readonly=True)[0] != "OK":
            raise OSError
        validity = box.response("UIDVALIDITY")[1][0].decode("ascii")
        if not validity.isdecimal():
            raise ValueError
        last = cursor.get(validity, 0)
        status, data = box.uid(
            "SEARCH", None, "UID", f"{last + 1}:*", "FROM", f'"{cfg.target}"', "SMALLER", "1048576"
        )
        if status != "OK":
            raise OSError
        ids = sorted(int(x) for x in data[0].split() if x.isdigit() and int(x) > last)
        batch = ids[:20] if last else ids[-20:]
        entries = []
        for uid in batch:
            status, parts = box.uid("FETCH", str(uid), "(BODY.PEEK[]<0.1048576>)")
            if status != "OK":
                raise OSError
            for item in parts:
                if not isinstance(item, tuple):
                    continue
                try:
                    parsed = parse(item[1], cfg)
                except (ValueError, LookupError, TypeError, OverflowError):
                    continue
                if parsed:
                    entries.append((f"{validity}:{uid}", *parsed))
        return entries, ({validity: batch[-1]} if batch else cursor)
