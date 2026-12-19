"""Owner DM only. Outbound SMTP is never retried on an ambiguous failure."""

import asyncio
import hashlib
import json
import logging
import sqlite3
from contextlib import suppress
from dataclasses import dataclass
from functools import partial
from io import BytesIO
from threading import Event
from time import time

import nextcord as nc
from nextcord.ext import commands

from .. import mail
from ..i18n import option, personal, tr
from ..lifecycle import managed
from ..storage.direct import direct_text
from ..ui.forms import Form, button, direct, is_owner
from ..ui.theme import DONE, ERROR, IDLE, INFO, SUCCESS, WARN, display

COLORS = {"urgent": ERROR, "normal": WARN, "info": INFO, "done": DONE}
logger = logging.getLogger(__name__)


@dataclass
class Alert:
    id: int
    subject: str
    body: str
    stamp: int
    mid: str | None
    attempts: int

    def embed(self, cfg, t, done=False):
        title = self.subject.casefold()
        tag = (
            "urgent"
            if any(x in title for x in ("urgent", "緊急", "至急"))
            else "info"
            if any(x in title for x in ("info", "資訊", "情報"))
            else "normal"
        )
        card = nc.Embed(
            title=display(self.subject, 120),
            description=nc.utils.escape_markdown(self.body)[:1950],
            colour=COLORS["done" if done else tag],
        )
        card.add_field(name=t("sender"), value=cfg.target)
        card.add_field(name=t("stamp"), value=f"<t:{self.stamp}:R>")
        card.add_field(name=t("tag"), value=t("done" if done else tag))
        return card


class Actions(nc.ui.View):
    def __init__(self, cog, t):
        super().__init__(timeout=None, prevent_update=False)
        for key, icon, style in (
            ("quick", "✉️", nc.ButtonStyle.primary),
            ("done", "✅", nc.ButtonStyle.success),
            ("later", "⏰", nc.ButtonStyle.secondary),
        ):
            button(self, key, t(key), cog.action, module="dm", emoji=icon, style=style)


class Binding(nc.ui.View):
    def __init__(self, cog, channel, state, t):
        super().__init__(timeout=90)
        self.cog, self.channel, self.state, self.t = cog, channel, state, t
        self.automatic = state[0] == "unset" and cog.cfg.auto_bind
        self.bound = self.automatic or state[:3] == ("mail", channel, cog.identity)
        key = "unbind_dm" if self.bound else "bind_dm"
        button(
            self,
            key,
            t(key),
            self.choose,
            module="dm",
            emoji="🔓" if self.bound else "📌",
            style=nc.ButtonStyle.danger if self.bound else nc.ButtonStyle.primary,
        )

    async def choose(self, action, ix):
        if not is_owner(self.cog.bot, ix) or ix.channel.id != self.channel:
            return await ix.response.send_message(self.t("denied"), ephemeral=True)
        await self.cog.change_binding(self, ix)


class DotMail(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.db = bot.storage.db
        self.owner = bot.settings.owner_id
        self.cfg = bot.settings.mail
        self.account = hashlib.sha256(
            json.dumps(
                [self.owner, self.cfg.address, self.cfg.target, self.cfg.imap, self.cfg.subject]
            ).encode()
        ).hexdigest()
        self.identity = hashlib.sha256((self.account + self.cfg.smtp).encode()).hexdigest()
        self.direct = bot.storage.direct
        bot.add_view(Actions(self, partial(tr, bot.settings.default)))
        self.tasks = []
        self.lock = asyncio.Lock()
        self.send_lock = asyncio.Lock()
        self.stop = Event()
        self.pending_delivery = asyncio.Event()
        self.unwritten_receipt = None

    async def reply_target(self, reference):
        if reference is not None:
            rows = await self.db.execute_fetchall(
                """SELECT subject,email_message_id FROM mail_exchange
                WHERE account=? AND discord_message_id=?
                UNION ALL
                SELECT o.subject,o.mid FROM mail_receipt r JOIN outbox o ON o.id=r.outbox_id
                WHERE o.account=? AND r.message=? LIMIT 1""",
                (self.account, reference, self.account, reference),
            )
        else:
            now = int(time())
            rows = await self.db.execute_fetchall(
                """SELECT subject,email_message_id FROM mail_exchange
                WHERE account=? AND updated_at BETWEEN ? AND ?
                ORDER BY updated_at DESC,rowid DESC LIMIT 1""",
                (self.account, now - 86400, now),
            )
        return rows[0] if rows else None

    async def transmit(self, event, body, reply=None, *, reference=None):
        if not body.strip() or len(body) > 4000:
            return "invalid"
        # Enter the FIFO before any I/O so a Reply cannot overtake its parent.
        async with self.send_lock:
            claim = await self.db.execute(
                "INSERT OR IGNORE INTO sent VALUES(?,?)", (self.account, event)
            )
            if not claim.rowcount:
                return "duplicate"
            # The SMTP worker cannot be cancelled once started. Keep its place
            # until the result and the new reply target have been recorded.
            sending = asyncio.create_task(self.send_and_record(event, body, reply, reference))
            try:
                return await asyncio.shield(sending)
            except asyncio.CancelledError:
                await sending
                raise

    async def send_and_record(self, event, body, reply, reference):
        try:
            target = reply or await self.reply_target(reference)
            subject, mid = await asyncio.to_thread(mail.send, self.cfg, body, target)
        except Exception:
            return "uncertain"
        try:
            await self.db.execute(
                "INSERT INTO mail_exchange VALUES(?,?,?,?,?,1)",
                (self.account, event, subject, mid, int(time())),
            )
        except Exception:
            # SMTP already accepted the message. Never encourage a second send.
            logger.error("Could not save Dot reply target")
        return "sent"

    @direct("dot")
    @managed
    async def dot(self, ix: nc.Interaction, body: str = option("body", max_length=4000)):
        await ix.response.defer(ephemeral=True)
        t = await personal(self.bot, ix)
        result = await self.transmit(ix.id, body) if is_owner(self.bot, ix) else "denied"
        await ix.edit_original_message(content=t(result))

    @direct("dotbind")
    @managed
    async def dotbind(self, ix: nc.Interaction):
        await ix.response.defer(ephemeral=True)
        t = await personal(self.bot, ix)
        if not is_owner(self.bot, ix):
            return await ix.edit_original_message(content=t("denied"))
        state = await self.direct.get(self.owner)
        view = Binding(self, ix.channel.id, state, t)
        key = (
            "binding_auto"
            if view.automatic
            else "binding_active"
            if view.bound
            else "binding_prompt"
        )
        text = t(key, target=self.cfg.target)
        await ix.edit_original_message(
            embed=nc.Embed(
                title=t("dotbind"), description=text, colour=SUCCESS if view.bound else IDLE
            ),
            view=view,
        )

    @managed
    async def change_binding(self, view, ix):
        if not is_owner(self.bot, ix) or ix.channel.id != view.channel or self.direct.lock.locked():
            return await ix.response.send_message(view.t("denied"), ephemeral=True)
        async with self.direct.lock:
            if ix.is_expired():
                return
            if view.is_finished() or await self.direct.get(self.owner) != view.state:
                return await ix.response.edit_message(
                    content=view.t("stale"), embed=None, view=None
                )
            if view.bound:
                await self.direct.set(ix, "off")
                text = view.t("dm_unbound")
            else:
                await self.direct.set(ix, "mail", self.identity)
                text = view.t("dm_bound", target=self.cfg.target)
            view.stop()
            try:
                await ix.response.edit_message(
                    embed=nc.Embed(
                        title=view.t("dotbind"),
                        description=text,
                        colour=IDLE if view.bound else SUCCESS,
                    ),
                    view=None,
                )
            except BaseException:
                if not view.bound:
                    # Do not leave forwarding on when the confirmation failed.
                    await self.direct.set(ix, "off")
                raise
            if not view.bound and view.state[:2] == ("ai", ix.channel.id):
                rows = await self.db.execute_fetchall(
                    "SELECT card FROM workspace WHERE guild=0 AND thread=?", (self.owner,)
                )
                if rows and rows[0][0]:
                    with suppress(nc.HTTPException):
                        await ix.channel.get_partial_message(rows[0][0]).edit(
                            embed=nc.Embed(description=view.t("dm_paused"), colour=IDLE), view=None
                        )

    async def pending_reaction(self, msg):
        with suppress(Exception):
            async with asyncio.timeout(5):
                await msg.add_reaction("📨")

    @commands.Cog.listener()
    @managed
    async def on_message(self, msg):
        text = direct_text(msg, self.owner)
        if not text:
            return
        explicit = text.casefold().startswith("dot:")
        async with self.direct.lock:
            if not await self.direct.claim(
                msg,
                "explicit" if explicit else "mail",
                self.identity,
                auto_bind=self.cfg.auto_bind and len(text) <= 4000,
            ):
                return
        ref = getattr(msg, "reference", None)
        reference = None
        if ref is not None or getattr(msg, "type", None) == nc.MessageType.reply:
            # An unresolved or foreign Reply must never select the latest thread.
            reference = 0
            if getattr(ref, "channel_id", msg.channel.id) == msg.channel.id and not getattr(
                ref, "guild_id", None
            ):
                reference = getattr(ref, "message_id", None) or 0
        async with asyncio.TaskGroup() as tasks:
            if not explicit:
                tasks.create_task(self.pending_reaction(msg))
            result = await self.transmit(
                msg.id, text[4:].strip() if explicit else text, reference=reference
            )
        if not explicit:
            with suppress(Exception):
                await msg.remove_reaction("📨", self.bot.user)
            with suppress(Exception):
                await msg.add_reaction("✅" if result == "sent" else "⚠️")
            if result == "sent":
                return
        loc = await self.bot.storage.languages.get(None, self.owner, self.bot.settings.default)
        await msg.channel.send(tr(loc, result))

    async def poll(self, *, watch=False):
        rows = await self.db.execute_fetchall(
            "SELECT cursor FROM mailbox WHERE account=?", (self.account,)
        )
        cursor = json.loads(rows[0][0]) if rows else {}
        inbox = mail.Inbox(self.cfg, self.stop)
        try:
            while not self.stop.is_set():
                items, cursor, more = await self.imap_call(inbox, inbox.receive, cursor)
                await self.enqueue(items, cursor)
                if not more:
                    break
            if watch and not self.stop.is_set():
                return await self.imap_call(inbox, inbox.idle)
        finally:
            with suppress(Exception):
                await asyncio.to_thread(inbox.close)

    async def imap_call(self, inbox, operation, *args):
        # Cancelling to_thread alone leaves the worker using the socket.
        worker = asyncio.create_task(asyncio.to_thread(operation, *args))
        try:
            return await asyncio.shield(worker)
        except asyncio.CancelledError:
            self.stop.set()
            if not (await asyncio.wait([worker], timeout=0.75))[0]:
                with suppress(OSError):
                    inbox.interrupt()
            with suppress(Exception):
                await worker
            raise

    async def enqueue(self, items, cursor):
        await self.db.executemany(
            """INSERT OR IGNORE INTO outbox(account,uid,mid,subject,body,stamp,due)
            SELECT ?,?,?,?,?,?,0 WHERE NOT EXISTS(SELECT 1 FROM mail_exchange
            WHERE account=? AND email_message_id=? AND outgoing=1)""",
            [(self.account, *row, self.account, row[1]) for row in items],
        )
        await self.db.execute(
            "INSERT OR REPLACE INTO mailbox VALUES(?,?)", (self.account, json.dumps(cursor))
        )
        if items:
            self.pending_delivery.set()

    async def save_receipt(self):
        # No further deliveries while we have an acknowledged DM only in memory.
        if self.unwritten_receipt is not None:
            try:
                await self.db.execute(
                    """INSERT INTO mail_receipt(outbox_id,message,delivered_at)
                    VALUES(?,?,?) ON CONFLICT(outbox_id) DO NOTHING""",
                    self.unwritten_receipt,
                )
            except sqlite3.Error:
                logger.error("Dot delivery receipt not yet durable, pausing DM deliveries")
                return False
            self.unwritten_receipt = None
        return True

    async def apply_receipt(self, alert_id, message):
        try:
            # The trigger writes the mapping and deletes the journal entry atomically.
            await self.db.execute(
                "UPDATE outbox SET message=?,due=NULL WHERE id=? AND account=?",
                (message, alert_id, self.account),
            )
        except sqlite3.Error:
            logger.warning("Dot DM delivered, retrying the receipt update only")

    async def deliver(self):
        async with self.lock:
            if not await self.save_receipt():
                return
            pending = await self.db.execute_fetchall(
                """SELECT r.outbox_id,r.message FROM mail_receipt r
                JOIN outbox o ON o.id=r.outbox_id WHERE o.account=?""",
                (self.account,),
            )
            for alert_id, message in pending:
                await self.apply_receipt(alert_id, message)
            now = int(time())
            rows = await self.db.execute_fetchall(
                """SELECT id,subject,body,stamp,mid,attempts FROM outbox
                WHERE account=? AND done=0 AND due<=? AND attempts<3
                AND NOT EXISTS(SELECT 1 FROM mail_receipt WHERE outbox_id=outbox.id)
                ORDER BY due,id LIMIT 5""",
                (self.account, now),
            )
            if not rows:
                return
            for row in rows:
                alert = Alert(*row)
                claim = await self.db.execute(
                    """UPDATE outbox SET attempts=attempts+1,due=?
                    WHERE id=? AND due<=? AND done=0""",
                    (now + 60 * (2**alert.attempts), alert.id, now),
                )
                if not claim.rowcount:
                    continue
                try:
                    owner = self.bot.get_user(self.owner) or await self.bot.fetch_user(self.owner)
                    if getattr(owner, "id", self.owner) != self.owner or getattr(
                        owner, "bot", False
                    ):
                        continue
                    stamp = f"-# <t:{alert.stamp}:f>"
                    text = f"{alert.body}\n{stamp}"
                    mentions = nc.AllowedMentions.none()
                    if len(alert.body) > 1950 or len(text.encode("utf-16-le")) > 4000:
                        with nc.File(BytesIO(alert.body.encode()), filename="message.txt") as file:
                            msg = await owner.send(
                                content=stamp, allowed_mentions=mentions, file=file
                            )
                    else:
                        msg = await owner.send(
                            content=text, allowed_mentions=mentions, suppress_embeds=True
                        )
                except Exception:
                    continue
                self.unwritten_receipt = (alert.id, msg.id, int(time()))
                if not await self.save_receipt():
                    return
                await self.apply_receipt(alert.id, msg.id)

    @managed
    async def action(self, action, ix, text=None, *, mid=None):
        t = await personal(self.bot, ix)
        if not is_owner(self.bot, ix) or self.lock.locked():
            return await ix.response.send_message(t("denied"), ephemeral=True)
        async with self.lock:
            rows = await self.db.execute_fetchall(
                """SELECT id,subject,body,stamp,mid,attempts FROM outbox
                WHERE account=? AND message=? AND done=0 AND due IS NULL""",
                (self.account, mid or ix.message.id),
            )
            if not rows:
                return await ix.response.send_message(t("stale"), ephemeral=True)
            alert = Alert(*rows[0])
            if action == "quick":
                return await ix.response.send_modal(
                    Form(
                        t("quick"),
                        partial(self.action, "reply", mid=ix.message.id),
                        (t("body"), 4000, None),
                        module="dm",
                        action="reply",
                    )
                )
            if action == "reply":
                await ix.response.defer(ephemeral=True, with_message=True)
                result = await self.transmit(ix.id, text, (alert.subject, alert.mid))
                return await ix.edit_original_message(content=t(result))
            if action == "done":
                await self.db.execute("UPDATE outbox SET done=1,due=NULL WHERE id=?", (alert.id,))
                await ix.response.edit_message(embed=alert.embed(self.cfg, t, True), view=None)
            elif action == "later":
                await self.db.execute(
                    "UPDATE outbox SET due=?,attempts=0 WHERE id=?", (int(time()) + 900, alert.id)
                )
                card = alert.embed(self.cfg, t)
                card.colour = IDLE
                await ix.response.edit_message(content=t("snoozed"), embed=card, view=None)

    async def monitor(self):
        while not self.stop.is_set():
            try:
                if await self.poll(watch=True):
                    continue
            except Exception:
                logger.warning("Dot inbox unavailable, retrying by polling")
            await asyncio.sleep(self.cfg.poll_seconds)

    async def deliveries(self):
        while not self.stop.is_set():
            self.pending_delivery.clear()
            try:
                await self.deliver()
            except Exception:
                logger.warning("Dot delivery processing failed, retrying on next check")
            with suppress(TimeoutError):
                await asyncio.wait_for(self.pending_delivery.wait(), timeout=10)

    @commands.Cog.listener()
    async def on_ready(self):
        if not self.tasks and not self.bot.stopping:
            self.stop.clear()
            self.tasks = [
                asyncio.create_task(self.monitor()),
                asyncio.create_task(self.deliveries()),
            ]

    async def shutdown(self):
        self.stop.set()
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        self.tasks.clear()
        await self.save_receipt()
