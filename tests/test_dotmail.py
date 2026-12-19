"""Offline DM gateway, SMTP and read-only IMAP acceptance tests."""

import asyncio
import json
import sqlite3
from dataclasses import replace
from importlib.resources import files
from threading import Event
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, call

import nextcord as nc
import pytest
from test_direct_and_embeddings import choose, deliveries, dispatch
from test_milestone2 import cfg as cfg
from test_milestone2 import email_raw, interaction, msg
from test_milestone2 import smtp as smtp

from echobrain import mail
from echobrain.bootstrap import application
from echobrain.cogs import ai, dotmail
from echobrain.i18n import tr
from echobrain.settings import MailSettings, Settings


@pytest.fixture
def bridge(cfg):
    return replace(cfg, mail=MailSettings("test@example.org", "example", "target@example.org"))


def event(ix, mid, ref=None):
    message = msg(ix, "hello", mid)
    if ref is not None:
        message.type = nc.MessageType.reply
        message.reference = NS(message_id=ref, channel_id=ix.channel.id)
    message.add_reaction = AsyncMock()
    message.remove_reaction = AsyncMock()
    return message


def test_defaults_and_configuration(monkeypatch):
    for key, value in {
        "OWNER_DISCORD_ID": "3",
        "DOTMAIL_ENABLED": "true",
        "GPT_EMAIL": "test@example.org",
        "GPT_APP_PASSWORD": "example",
        "DOT_TARGET_EMAIL": "target@example.org",
    }.items():
        monkeypatch.setenv(key, value)
    for key in ("DOTMAIL_AUTO_BIND", "DOT_SUBJECT_OPTIONAL", "DOTMAIL_POLL_SECONDS"):
        monkeypatch.delenv(key, raising=False)
    conf = Settings.from_env().mail
    assert conf.auto_bind and not conf.subject_optional and conf.poll_seconds == 20
    monkeypatch.setenv("DOTMAIL_AUTO_BIND", "false")
    monkeypatch.setenv("DOT_SUBJECT_OPTIONAL", "true")
    monkeypatch.setenv("DOTMAIL_POLL_SECONDS", "5")
    adjusted = Settings.from_env().mail
    assert not adjusted.auto_bind and adjusted.subject_optional and adjusted.poll_seconds == 5
    for invalid in ("0", "-1", "3601", "bad"):
        monkeypatch.setenv("DOTMAIL_POLL_SECONDS", invalid)
        with pytest.raises(ValueError):
            Settings.from_env()
    monkeypatch.setenv("DOTMAIL_ENABLED", "false")
    assert Settings.from_env().mail is None


async def test_auto_bind_only_owner_plain_dm_then_pause_resume(bridge, smtp):
    ix = interaction(nc.DMChannel)
    async with application(bridge) as bot:
        for i, content in enumerate(
            (" /dot", "/workspace", "!help", "／指令", "！", "?", ".", " "), 10
        ):
            await dispatch(bot, msg(ix, content, i))
        for i, change in enumerate(
            (
                {"channel": Mock(spec=nc.GroupChannel)},
                {"guild": NS(id=4)},
                {"channel": Mock(spec=nc.TextChannel)},
                {"author": NS(id=7, bot=False)},
                {"author": NS(id=3, bot=True)},
                {"webhook_id": 7},
                {"channel": Mock(spec=nc.DMChannel, recipient=NS(id=7))},
                {"type": nc.MessageType.pins_add},
                {"reference": NS(type=nc.MessageReferenceType.forward)},
            ),
            20,
        ):
            message = event(ix, i)
            vars(message).update(change)
            await dispatch(bot, message)
        assert (await bot.storage.direct.get(3))[0] == "unset"
        smtp.assert_not_called()
        first = event(ix, 100)
        await asyncio.gather(dispatch(bot, first), dispatch(bot, first))
        assert (await bot.storage.direct.get(3))[:2] == ("mail", 5)
        assert deliveries(smtp).call_count == 1
        assert first.add_reaction.await_args_list == [call("📨"), call("✅")]
        first.remove_reaction.assert_awaited_once_with("📨", bot.user)
        ix.channel.send.assert_not_awaited()
    async with application(bridge) as bot:
        await dispatch(bot, first)
        assert (await choose(bot, ix)).bound
    async with application(bridge) as bot:
        await dispatch(bot, event(ix, 900))
        assert deliveries(smtp).call_count == 1
        await dispatch(bot, msg(ix, "dot: manual", 901))
        assert deliveries(smtp).call_count == 2
        assert (await bot.storage.direct.get(3))[0] == "off"
        ix.id = 902
        assert not (await choose(bot, ix)).bound
        await dispatch(bot, event(ix, 903))
        assert deliveries(smtp).call_count == 3


async def test_pause_before_first_message_and_disable_auto_bind(bridge, cfg, smtp):
    ix = interaction(nc.DMChannel)
    async with application(bridge) as bot:
        assert (await choose(bot, ix)).automatic
    async with application(bridge) as bot:
        await dispatch(bot, event(ix, 900))
        smtp.assert_not_called()
        await choose(bot, ix)
    async with application(cfg) as bot:
        await dispatch(bot, event(ix, 901))
        assert smtp.call_count == 1  # Manual binding still active.


async def test_auto_binding_revoked_by_configuration_and_master_switch(bridge, cfg, smtp):
    ix = interaction(nc.DMChannel)
    async with application(bridge) as bot:
        await dispatch(bot, event(ix, 100))
    async with application(cfg) as bot:
        await dispatch(bot, event(ix, 101))
        assert (await bot.storage.direct.get(3))[0] == "off"
        await choose(bot, ix)
    async with application(replace(bridge, extensions=frozenset())) as bot:
        assert bot.get_cog("DotMail") is None
        await dispatch(bot, event(ix, 900))
    async with application(bridge) as bot:
        await dispatch(bot, event(ix, 901))
        assert smtp.call_count == 1


async def test_workspace_switch_persists_and_archive_does_not_rebind(bridge, smtp, monkeypatch):
    ix = interaction(nc.DMChannel)
    sdk = AsyncMock(side_effect=TimeoutError)
    monkeypatch.setattr(ai, "complete", sdk)
    async with application(bridge) as bot:
        await dispatch(bot, event(ix, 100))
        cog = bot.get_cog("AI")
        await cog.workspace.callback(cog, ix)
        assert (await bot.storage.direct.get(3))[0] == "ai"
    async with application(bridge) as bot:
        await dispatch(bot, event(ix, 901))
        sdk.assert_awaited_once()
        ix.id = 902
        ix.message = ix.channel.cache[10]
        await bot.get_cog("AI").action("archive", ix)
        assert (await bot.storage.direct.get(3))[0] == "off"
    async with application(bridge) as bot:
        await dispatch(bot, event(ix, 903))
        assert smtp.call_count == 1 and sdk.await_count == 1


async def test_failed_workspace_setup_leaves_forwarding_paused(bridge, smtp):
    ix = interaction(nc.DMChannel)
    async with application(bridge) as bot:
        await dispatch(bot, event(ix, 100))
        ix.channel.send.side_effect = TimeoutError
        cog = bot.get_cog("AI")
        await cog.workspace.callback(cog, ix)
        assert (await bot.storage.direct.get(3))[0] == "off"
    async with application(bridge) as bot:
        await dispatch(bot, event(ix, 901))
        assert smtp.call_count == 1


@pytest.mark.parametrize("failed", [False, True])
async def test_reaction_errors_independent_of_smtp(bridge, smtp, failed):
    ix = interaction(nc.DMChannel)
    first = event(ix, 100)
    first.add_reaction.side_effect = PermissionError
    first.remove_reaction.side_effect = TimeoutError
    if failed:
        smtp.side_effect = OSError("private diagnostic")
    async with application(bridge) as bot:
        await dispatch(bot, first)
        await dispatch(bot, first)
        assert smtp.call_count == 1
        assert first.add_reaction.await_args_list == [call("📨"), call("⚠️" if failed else "✅")]
        first.remove_reaction.assert_awaited_once()
        if failed:
            ix.channel.send.assert_awaited_once_with(tr("en-US", "uncertain"))
            assert not await bot.storage.db.execute_fetchall("SELECT * FROM mail_exchange")
        else:
            ix.channel.send.assert_not_awaited()


async def test_long_chat_and_explicit_reply_over_newer_mail_across_restart(
    bridge, smtp, monkeypatch
):
    ix = interaction(nc.DMChannel)
    body = "十" * 1951
    files_sent = []

    async def send(**kwargs):
        if "file" in kwargs:
            files_sent.append(kwargs["file"].fp.read())
        return NS(id=49 + owner.send.await_count)

    owner = NS(send=AsyncMock(side_effect=send))
    async with application(bridge) as bot:
        lookup = Mock(return_value=owner)
        monkeypatch.setattr(bot, "get_user", lookup)
        cog = bot.get_cog("DotMail")
        await cog.enqueue(
            [
                ("1:1", "<one@example.org>", "[Dot] One", body, 10),
                ("1:2", "<two@example.org>", "Re: [Dot] Two", "@everyone <@3>", 11),
            ],
            {"1": 2},
        )
        await cog.deliver()
        assert lookup.call_args_list == [call(3), call(3)]
        first, second = (c.kwargs for c in owner.send.await_args_list)
        assert files_sent == [body.encode()] and first["file"].filename == "message.txt"
        assert first["content"] == "-# <t:10:f>"
        assert second["content"] == "@everyone <@3>\n-# <t:11:f>"
        for kwargs in (first, second):
            assert kwargs["allowed_mentions"].to_dict() == nc.AllowedMentions.none().to_dict()
            assert "embed" not in kwargs
    async with application(bridge) as bot:
        await dispatch(bot, event(ix, 100))
        latest = deliveries(smtp).call_args.args[0]
        assert latest["In-Reply-To"] == "<two@example.org>"
        assert latest["Subject"] == "Re: [Dot] Two"
        await bot.storage.db.execute("UPDATE mail_exchange SET updated_at=1")
        await dispatch(bot, event(ix, 101, 50))
        sent = deliveries(smtp).call_args
        letter = sent.args[0]
        assert letter["Subject"] == "Re: [Dot] One"
        assert letter["In-Reply-To"] == letter["References"] == "<one@example.org>"
        assert sent.kwargs["to_addrs"] == [bridge.mail.target]
        assert letter["Message-ID"].startswith("<") and letter["Message-ID"].endswith(
            "@example.org>"
        )
        assert latest["Message-ID"] != letter["Message-ID"]
    async with application(bridge) as bot:
        await dispatch(bot, event(ix, 102))
        assert deliveries(smtp).call_args.args[0]["In-Reply-To"] == letter["Message-ID"]
        await dispatch(bot, event(ix, 103, 100))
        assert deliveries(smtp).call_args.args[0]["In-Reply-To"] == latest["Message-ID"]
        for mid, ref in ((104, 999), (105, 50), (106, None)):
            unknown = event(ix, mid, ref)
            if mid == 105:
                unknown.reference.channel_id = 15
            if mid == 106:
                unknown.type = nc.MessageType.reply
            await dispatch(bot, unknown)
            fresh = deliveries(smtp).call_args.args[0]
            assert fresh["Subject"] == bridge.mail.subject
            assert "In-Reply-To" not in fresh and "References" not in fresh


async def test_24_hour_boundary_and_failed_mail(bridge, smtp, monkeypatch):
    ix = interaction(nc.DMChannel)
    now = 100000
    monkeypatch.setattr(dotmail, "time", lambda: now)
    async with application(bridge) as bot:
        await dispatch(bot, event(ix, 100))
        original = deliveries(smtp).call_args.args[0]
        now += 86400
        await dispatch(bot, event(ix, 101))
        assert deliveries(smtp).call_args.args[0]["In-Reply-To"] == original["Message-ID"]
        now += 86000
        smtp.side_effect = TimeoutError
        await dispatch(bot, event(ix, 102))
        smtp.side_effect = None
        now += 401
        await dispatch(bot, event(ix, 103))
        assert "In-Reply-To" not in deliveries(smtp).call_args.args[0]
        await bot.get_cog("DotMail").enqueue(
            [("2:1", str(original["Message-ID"]), "[Dot]", "echo", 100)], {"2": 1}
        )
        assert not await bot.storage.db.execute_fetchall("SELECT * FROM outbox")


async def test_v4_mail_history_upgrade(bridge):
    root = files("echobrain.storage").joinpath("migrations")
    with sqlite3.connect(bridge.data / "echobrain.sqlite3") as db:
        for name in (
            "001_initial.sql",
            "002_integrations.sql",
            "003_direct.sql",
            "004_bindings.sql",
        ):
            db.executescript(root.joinpath(name).read_text())
        db.execute("INSERT INTO dm_route VALUES(3,5,'off',NULL,1)")
        db.execute("""INSERT INTO outbox(account,uid,mid,subject,body,stamp,message)
        VALUES('account','1:1','<one@example.org>','[Dot]','old',12,10)""")
    async with application(bridge) as bot:
        assert (await bot.storage.direct.get(3))[0] == "off"
        assert await bot.storage.db.execute_fetchall(
            "SELECT discord_message_id,email_message_id,updated_at FROM mail_exchange"
        ) == [(10, "<one@example.org>", 12)]


def test_optional_subject_keeps_sender_and_loop_checks(bridge):
    optional = replace(bridge.mail, subject_optional=True)
    missing = email_raw().replace(b"Subject: [Dot] Urgent\n", b"")
    for raw in (missing, email_raw(subject=""), email_raw(subject="Lunch")):
        assert not mail.parse(raw, bridge.mail)
        assert mail.parse(raw, optional)[2] == "hello"
    for raw in (
        email_raw(sender="target@example.org.invalid"),
        email_raw(sender="test@example.org"),
        email_raw(sender="other@example.org, target@example.org"),
        b"From: target@example.org\n" + email_raw(),
        b"Subject: duplicate\n" + email_raw(),
        b"X-EchoBrain-Dot: outgoing\n" + email_raw(),
    ):
        assert not mail.parse(raw, optional)
    assert mail.parse(email_raw().replace(b"<abc@example.org>", b"bad"), optional)[0] is None
    subject = "[Dot] " + "Long " * 60
    assert mail.parse(email_raw(subject=subject), bridge.mail)[1] == subject.strip()


def mailbox(count=1, validity=b"4"):
    box = Mock(capabilities=("IMAP4REV1", "IDLE"))
    box.select.return_value = ("OK", [str(count).encode()])
    box.response.side_effect = lambda name: (name, [validity if name == "UIDVALIDITY" else None])

    def uid(op, *args):
        if op == "SEARCH":
            return "OK", [b" ".join(str(i).encode() for i in range(1, count + 1))]
        raw = email_raw().replace(b"abc@", args[0].encode() + b"@")
        return "OK", [(b"", raw)]

    box.uid.side_effect = uid
    box.socket.return_value.pending.return_value = 0
    box.readline.side_effect = [b"+ idling\r\n", b"* 1 EXISTS\r\n", b"EB1 OK complete\r\n"]
    return box


async def test_startup_drains_uid_batches_and_deduplicates_across_uidvalidity(bridge, monkeypatch):
    first, second, changed = mailbox(26), mailbox(26), mailbox(27, b"5")
    imap = Mock(side_effect=[first, second, changed])
    monkeypatch.setattr(mail.imaplib, "IMAP4_SSL", imap)
    async with application(bridge) as bot:
        cog = bot.get_cog("DotMail")
        await cog.poll()
        rows = await cog.db.execute_fetchall("SELECT uid FROM outbox ORDER BY id")
        assert rows == [(f"4:{i}",) for i in range(1, 27)]
        cursor = await cog.db.execute_fetchall("SELECT cursor FROM mailbox")
        assert json.loads(cursor[0][0]) == {"4": 26}
        assert imap.call_args.kwargs["timeout"] == 12
        first.select.assert_called_once_with("INBOX", readonly=True)
        assert first.uid.call_args_list[21].args[3] == "21:*"
        assert all(
            "BODY.PEEK" in c.args[2] for c in first.uid.call_args_list if c.args[0] == "FETCH"
        )
    async with application(bridge) as bot:
        cog = bot.get_cog("DotMail")
        await cog.poll()
        second.uid.assert_called_once()
        await cog.poll()
        assert await cog.db.execute_fetchall("SELECT count(*) FROM outbox") == [(27,)]


async def test_failed_delivery_retries_then_records_only_success(bridge, monkeypatch):
    owner = NS(id=3, send=AsyncMock(side_effect=[TimeoutError, NS(id=201)]))
    async with application(bridge) as bot:
        cog = bot.get_cog("DotMail")
        monkeypatch.setattr(bot, "get_user", lambda _: None)
        fetch = AsyncMock(return_value=owner)
        monkeypatch.setattr(bot, "fetch_user", fetch)
        await cog.enqueue([("1:1", "<one@example.org>", "[Dot]", "hi", 123)], {"1": 1})
        await cog.deliver()
        assert not await cog.reply_target(None)
        await cog.db.execute("UPDATE outbox SET due=1")
        await asyncio.gather(cog.deliver(), cog.deliver())
        assert await cog.reply_target(201) == ("[Dot]", "<one@example.org>")
        assert fetch.await_args_list == [call(3), call(3)]
        assert owner.send.await_count == 2
        assert await cog.db.execute_fetchall("SELECT attempts,due FROM outbox") == [(2, None)]


@pytest.mark.parametrize(
    "failure", ["unsupported", "refused", "disconnect", "runtime", "timeout", "fetch", "partial"]
)
async def test_monitor_falls_back_to_configured_interval(bridge, monkeypatch, failure):
    box = mailbox()
    if failure == "unsupported":
        box.capabilities = ("IMAP4REV1",)
    elif failure == "refused":
        box.readline.side_effect = [b"EB1 BAD no IDLE\r\n"]
    elif failure == "disconnect":
        box.readline.side_effect = [b"* BYE disconnected\r\n"]
    elif failure == "runtime":
        box.socket.side_effect = NotImplementedError
    elif failure == "timeout":
        box.readline.side_effect = TimeoutError
    elif failure == "fetch":
        box.uid.side_effect = [("OK", [b"1"]), ("NO", [])]
    elif failure == "partial":
        box.uid.side_effect = [("OK", [b"1"]), ("OK", [None])]
    monkeypatch.setattr(mail.imaplib, "IMAP4_SSL", Mock(return_value=box))
    async with application(replace(bridge, mail=replace(bridge.mail, poll_seconds=7))) as bot:
        cog = bot.get_cog("DotMail")
        pause = AsyncMock(side_effect=lambda _: cog.stop.set())
        monkeypatch.setattr(asyncio, "sleep", pause)
        await cog.monitor()
        pause.assert_awaited_once_with(7)
        box.logout.assert_called_once()
        if failure in ("fetch", "partial"):
            assert not await cog.db.execute_fetchall("SELECT * FROM mailbox")
        else:
            assert await cog.db.execute_fetchall("SELECT count(*) FROM outbox") == [(1,)]
        if failure == "unsupported":
            box.send.assert_not_called()


async def test_idle_wakeup_reconnect_shutdown_and_delivery(bridge, monkeypatch):
    first, second = mailbox(0), mailbox(1)
    first.socket.return_value.pending.return_value = 1
    imap = Mock(side_effect=[first, second])
    monkeypatch.setattr(mail.imaplib, "IMAP4_SSL", imap)
    waiting = asyncio.Event()
    delivered = asyncio.Event()
    loop = asyncio.get_running_loop()

    def wait(sockets, _write, _errors, timeout):
        assert sockets == [second.socket()] and 0 < timeout <= 0.5
        loop.call_soon_threadsafe(waiting.set)
        # A real blocking wait here must not block the asyncio loop.
        cog.stop.wait(timeout)
        return [], [], []

    monkeypatch.setattr(mail, "select", NS(select=wait))

    async def send(**kwargs):
        delivered.set()
        return NS(id=201)

    async with application(bridge) as bot:
        cog = bot.get_cog("DotMail")
        monkeypatch.setattr(bot, "get_user", lambda _: NS(id=3, send=send))
        await cog.on_ready()
        await cog.on_ready()
        await asyncio.wait_for(asyncio.gather(waiting.wait(), delivered.wait()), 3)
        await asyncio.wait_for(cog.shutdown(), 2)
        assert not cog.tasks
        assert imap.call_count == 2
        for box in (first, second):
            assert box.send.call_args_list == [call(b"EB1 IDLE\r\n"), call(b"DONE\r\n")]
            box.logout.assert_called_once()


def test_idle_renewal_and_arrival_during_search(bridge, monkeypatch):
    box = mailbox()
    monkeypatch.setattr(mail.imaplib, "IMAP4_SSL", Mock(return_value=box))
    inbox = mail.Inbox(bridge.mail, Event())
    inbox.receive({})
    assert inbox.idle(duration=0)
    box.send.assert_called_with(b"DONE\r\n")
    box.response.side_effect = None
    box.response.return_value = ("EXISTS", [b"1"])
    box.send.reset_mock()
    assert inbox.idle()
    box.send.assert_not_called()
    inbox.close()


async def test_shutdown_interrupts_stalled_idle_handshake(bridge, monkeypatch):
    box = mailbox(0)
    monkeypatch.setattr(mail.imaplib, "IMAP4_SSL", Mock(return_value=box))
    loop = asyncio.get_running_loop()
    reading = asyncio.Event()
    release = Event()

    def stalled():
        loop.call_soon_threadsafe(reading.set)
        release.wait(4)
        return b""

    box.readline.side_effect = stalled
    box.socket.return_value.shutdown.side_effect = lambda how: release.set()
    async with application(bridge) as bot:
        cog = bot.get_cog("DotMail")
        await cog.on_ready()
        await asyncio.wait_for(reading.wait(), 2)
        await asyncio.wait_for(cog.shutdown(), 2)
        assert release.is_set() and not cog.tasks
        box.logout.assert_called_once()
