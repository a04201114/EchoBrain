"""Offline regression tests for DM routing, IMAP buffering and receipt recovery."""

import asyncio
import imaplib
import io
import ssl
from contextlib import suppress
from threading import Event
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import nextcord as nc
import pytest
from test_direct_and_embeddings import choose, deliveries, dispatch
from test_dotmail import bridge as bridge
from test_dotmail import event
from test_milestone2 import cfg as cfg
from test_milestone2 import interaction
from test_milestone2 import smtp as smtp

from echobrain import mail
from echobrain.bootstrap import application
from echobrain.cogs import dotmail


@pytest.mark.parametrize("outcome", ["success", "failed", "cancelled"])
async def test_workspace_protects_dm_before_defer(bridge, smtp, monkeypatch, outcome):
    ix = interaction(nc.DMChannel)
    ix.id = 100
    deferred, resume = asyncio.Event(), asyncio.Event()

    async def defer(**kwargs):
        deferred.set()
        await resume.wait()
        if outcome == "failed":
            raise TimeoutError

    ix.response.defer.side_effect = defer
    async with application(bridge) as bot:
        ai = bot.get_cog("AI")
        answer = AsyncMock()
        monkeypatch.setattr(ai, "answer", answer)
        workspace = asyncio.create_task(ai.workspace.callback(ai, ix))
        await asyncio.wait_for(deferred.wait(), 2)
        message = event(ix, 101)
        message.content = "during switch"
        started = [asyncio.Event(), asyncio.Event()]

        async def listen(cog, entered):
            entered.set()
            await cog.on_message(message)

        listeners = asyncio.gather(
            listen(ai, started[0]), listen(bot.get_cog("DotMail"), started[1])
        )
        await asyncio.wait_for(asyncio.gather(*(s.wait() for s in started)), 2)
        smtp.assert_not_called()
        answer.assert_not_awaited()
        if outcome == "cancelled":
            workspace.cancel()
        resume.set()
        with suppress(TimeoutError, asyncio.CancelledError):
            await workspace
        await asyncio.wait_for(listeners, 2)
        smtp.assert_not_called()
        assert not bot.storage.direct.lock.locked()
        mode = (await bot.storage.direct.get(3))[0]
        next_message = event(ix, 102)
        next_message.content = "after switch"
        await asyncio.wait_for(dispatch(bot, next_message), 2)
        smtp.assert_not_called()
        if outcome == "success":
            assert mode == "ai"
            assert [c.args[4] for c in answer.await_args_list] == ["during switch", "after switch"]
        else:
            assert mode == "off"
            answer.assert_not_awaited()


async def test_cancelled_workspace_waiter_keeps_mail_paused_until_manual_resume(bridge, smtp):
    ix = interaction(nc.DMChannel)
    ix.id = 100
    async with application(bridge) as bot:
        ai = bot.get_cog("AI")
        started = asyncio.Event()

        async def switch():
            started.set()
            await ai.workspace.callback(ai, ix)

        async with bot.storage.direct.lock:
            task = asyncio.create_task(switch())
            await started.wait()
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(task, 2)
        await asyncio.wait_for(dispatch(bot, event(ix, 101)), 2)
        smtp.assert_not_called()
        assert (await bot.storage.direct.get(3))[0] == "off"
        ix.id = 102
        assert not (await choose(bot, ix)).bound
        await dispatch(bot, event(ix, 103))
        assert deliveries(smtp).call_count == 1


async def test_reply_follows_claim_order_despite_slow_reaction(bridge, smtp):
    ix = interaction(nc.DMChannel)
    first, reply = event(ix, 100), event(ix, 101, 100)
    first.content, reply.content = "parent", "child"
    pending, resume = asyncio.Event(), asyncio.Event()

    async def react(emoji):
        if emoji == "📨":
            pending.set()
            await resume.wait()
            raise PermissionError

    first.add_reaction.side_effect = react
    async with application(bridge) as bot:
        task = asyncio.create_task(dispatch(bot, first))
        try:
            await asyncio.wait_for(pending.wait(), 2)
            assert not bot.storage.direct.lock.locked()
            await asyncio.wait_for(dispatch(bot, reply), 2)
        finally:
            resume.set()
            await task
        await dispatch(bot, first)
        await dispatch(bot, reply)
        letters = [c.args[0] for c in deliveries(smtp).call_args_list]
        assert [letter.get_content().strip() for letter in letters] == ["parent", "child"]
        parent, child = letters
        assert "In-Reply-To" not in parent and "References" not in parent
        assert child["Subject"] == "Re: " + parent["Subject"]
        assert child["In-Reply-To"] == child["References"] == parent["Message-ID"]
        assert await bot.get_cog("DotMail").reply_target(100) == (
            parent["Subject"],
            parent["Message-ID"],
        )


async def test_cancelling_smtp_waiters_preserves_inflight_parent(bridge, smtp):
    ix = interaction(nc.DMChannel)
    loop = asyncio.get_running_loop()
    running, queued, resume = asyncio.Event(), asyncio.Event(), Event()

    def send(*args, **kwargs):
        loop.call_soon_threadsafe(running.set)
        if not resume.wait(4):
            raise TimeoutError

    deliveries(smtp).side_effect = send
    async with application(bridge) as bot:
        cog = bot.get_cog("DotMail")
        parent = asyncio.create_task(cog.on_message(event(ix, 100)))
        try:
            await asyncio.wait_for(running.wait(), 2)
            second = event(ix, 101)
            second.add_reaction.side_effect = lambda emoji: queued.set()
            waiting = asyncio.create_task(cog.on_message(second))
            await asyncio.wait_for(queued.wait(), 2)
            waiting.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(waiting, 2)
            parent.cancel()
        finally:
            resume.set()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(parent, 2)
        await asyncio.wait_for(dispatch(bot, event(ix, 102, 100)), 2)
        assert not cog.send_lock.locked() and not bot.storage.direct.lock.locked()
        first, last = deliveries(smtp).call_args_list
        assert last.args[0]["In-Reply-To"] == first.args[0]["Message-ID"]


class IdleStream(io.RawIOBase):
    """Supply one TLS read containing both the continuation and unsolicited data."""

    def __init__(self, notice):
        self.notice = notice
        self.timeout = 12
        self.now = 0
        self.writes = []
        self.data = b""

    def readable(self):
        return True

    def readinto(self, buf):
        if not self.data:
            assert self.timeout == 0, "a blocking probe would stall IDLE"
            raise ssl.SSLWantReadError
        size = min(len(buf), len(self.data))
        buf[:size], self.data = self.data[:size], self.data[size:]
        return size

    def gettimeout(self):
        return self.timeout

    def settimeout(self, timeout):
        self.timeout = timeout

    def pending(self):
        return 0

    def select(self, readers, writers, errors, timeout):
        assert self.timeout == 12 and 0 < timeout <= 0.5
        self.now += timeout
        return [], [], []

    def sendall(self, command):
        assert self.timeout == 12
        self.writes.append((command, self.now))
        if command == b"EB1 IDLE\r\n":
            self.data = b"+ idling\r\n" + self.notice
        elif command == b"DONE\r\n":
            if self.notice:
                self.data += b"* 1 EXISTS\r\n"[len(self.notice) :]
            self.data += b"EB1 OK done\r\n"


@pytest.mark.parametrize("notice", [b"* 1 EXISTS\r\n", b"* 1 EX", b""])
def test_idle_detects_python_read_ahead(bridge, monkeypatch, notice):
    stream = IdleStream(notice)
    box = object.__new__(imaplib.IMAP4)
    box.capabilities = ("IMAP4REV1", "IDLE")
    box.untagged_responses = {}
    box.sock = stream
    box.file = io.BufferedReader(stream)
    inbox = mail.Inbox(bridge.mail, Event())
    inbox.box = box
    monkeypatch.setattr(mail, "select", stream)
    monkeypatch.setattr(mail, "monotonic", lambda: stream.now)
    assert inbox.idle()
    assert stream.writes == [(b"EB1 IDLE\r\n", 0), (b"DONE\r\n", 0 if notice else 240)]
    assert stream.timeout == 12 and not stream.data


@pytest.mark.parametrize("restart", [False, True])
async def test_receipt_write_failure_never_resends_confirmed_dm(
    bridge, monkeypatch, restart, caplog
):
    now = 100000
    monkeypatch.setattr(dotmail, "time", lambda: now)
    owner = NS(id=3, send=AsyncMock(side_effect=[NS(id=501), NS(id=502), NS(id=503)]))
    async with application(bridge) as bot:
        monkeypatch.setattr(bot, "get_user", lambda _: owner)
        cog = bot.get_cog("DotMail")
        await cog.enqueue(
            [("1:1", "<original@example.org>", "[Dot] original", "hello", 100)], {"1": 1}
        )
        await cog.db.execute("""
            CREATE TEMP TRIGGER reject_receipt BEFORE UPDATE OF message ON outbox
            WHEN new.message IS NOT NULL BEGIN SELECT RAISE(ABORT, 'receipt unavailable'); END
        """)
        await cog.deliver()
        owner.send.assert_awaited_once()
        assert "retrying the receipt update only" in caplog.text
        assert await cog.db.execute_fetchall("SELECT message,delivered_at FROM mail_receipt") == [
            (501, now)
        ]
        assert await cog.reply_target(501) == ("[Dot] original", "<original@example.org>")
        now += 61
        await cog.deliver()
        owner.send.assert_awaited_once()
        if not restart:
            await cog.db.execute("DROP TRIGGER reject_receipt")
            await cog.deliver()
            assert not await cog.db.execute_fetchall("SELECT * FROM mail_receipt")
    now += 300
    async with application(bridge) as bot:
        monkeypatch.setattr(bot, "get_user", lambda _: owner)
        cog = bot.get_cog("DotMail")
        await cog.deliver()
        await cog.deliver()
        owner.send.assert_awaited_once()
        assert await cog.db.execute_fetchall("SELECT message,due,attempts FROM outbox") == [
            (501, None, 1)
        ]
        assert await cog.reply_target(501) == ("[Dot] original", "<original@example.org>")
        assert await cog.db.execute_fetchall("SELECT updated_at FROM mail_exchange") == [(100000,)]
        assert not await cog.db.execute_fetchall("SELECT * FROM mail_receipt")


async def test_first_receipt_write_retried_from_memory_before_more_sends(
    bridge, monkeypatch, caplog
):
    owner = NS(id=3, send=AsyncMock(side_effect=[NS(id=501), NS(id=502)]))
    async with application(bridge) as bot:
        monkeypatch.setattr(bot, "get_user", lambda _: owner)
        cog = bot.get_cog("DotMail")
        await cog.enqueue(
            [
                ("1:1", "<one@example.org>", "[Dot] one", "first", 100),
                ("1:2", "<two@example.org>", "[Dot] two", "second", 101),
            ],
            {"1": 2},
        )
        await cog.db.execute("""
            CREATE TEMP TRIGGER reject_journal BEFORE INSERT ON mail_receipt
            BEGIN SELECT RAISE(ABORT, 'unavailable'); END
        """)
        await cog.deliver()
        await cog.db.execute("UPDATE outbox SET due=1")
        await cog.deliver()
        owner.send.assert_awaited_once()
        assert "pausing DM deliveries" in caplog.text
        await cog.db.execute("DROP TRIGGER reject_journal")
        await cog.deliver()
        assert owner.send.await_count == 2
        assert await cog.reply_target(501) == ("[Dot] one", "<one@example.org>")
        assert await cog.reply_target(502) == ("[Dot] two", "<two@example.org>")
