"""Persistent owner DM routing. Route changes share the DM workspace lock."""

import asyncio
from contextlib import asynccontextmanager

import nextcord as nc


def owner_dm(channel, owner):
    if not isinstance(channel, nc.DMChannel):
        return False
    # Gateway DMs can omit the recipient. The author must still match the owner.
    return channel.recipient is None or channel.recipient.id == owner


def direct_text(msg, owner):
    if (
        not owner
        or msg.author.id != owner
        or msg.author.bot
        or msg.webhook_id
        or getattr(getattr(msg, "reference", None), "type", None) == nc.MessageReferenceType.forward
        or not owner_dm(msg.channel, owner)
        or getattr(msg, "guild", None) is not None
        or getattr(msg, "type", nc.MessageType.default)
        not in (nc.MessageType.default, nc.MessageType.reply)
    ):
        return ""
    text = msg.content.strip()
    if text.startswith(("/", "／", "!", "！", ".", "?", "？")):
        return ""
    return text


class Direct:
    def __init__(self, db):
        self.db = db
        self.lock = asyncio.Lock()
        self._pause_pending = False

    @asynccontextmanager
    async def switch_to_ai(self, ix):
        # Fail closed even if cancelled while waiting for the current DM handler.
        self._pause_pending = True
        async with self.lock:
            if (await self.get(ix.user.id))[0] != "ai":
                await self.set(ix, "off")
            self._pause_pending = False
            yield

    async def get(self, owner):
        rows = await self.db.execute_fetchall(
            "SELECT mode,channel,account,since FROM dm_route WHERE owner=?", (owner,)
        )
        # A cancelled lock waiter must also look paused to the /dotbind panel.
        if self._pause_pending and (not rows or rows[0][0] != "ai"):
            return ("off", None, None, 0)
        return tuple(rows[0]) if rows else ("unset", None, None, 0)

    async def configure(self, owner, mail):
        # Revocation must leave an explicit pause. Deleting a route would make
        # the next message eligible for automatic forwarding again.
        await self.db.execute(
            """UPDATE dm_route SET mode='off',account=NULL,automatic=0
            WHERE mode='mail' AND (owner IS NOT ? OR account IS NOT ?
            OR (automatic=1 AND NOT ?))""",
            (owner, mail.identity if mail else None, bool(mail and mail.cfg.auto_bind)),
        )
        if owner:
            await self.db.execute(
                """INSERT OR IGNORE INTO dm_route(owner,channel,mode,since)
                SELECT ?,0,'off',0 WHERE EXISTS(SELECT 1 FROM dm_route WHERE owner!=?)""",
                (owner, owner),
            )

    async def set(self, ix, mode, account=None):
        await self.db.execute(
            "INSERT OR REPLACE INTO dm_route(owner,channel,mode,account,since) VALUES(?,?,?,?,?)",
            (ix.user.id, ix.channel.id, mode, account, ix.id),
        )
        if mode == "mail":
            self._pause_pending = False

    async def claim(self, msg, mode, account=None, *, auto_bind=False):
        # The gateway can replay a message across a reconnect or a route change.
        # Never deliver a pre-confirmation event to the newly selected service.
        if mode != "explicit":
            active, channel, identity, since = await self.get(msg.author.id)
            if active == "unset" and mode == "mail" and auto_bind:
                bound = await self.db.execute(
                    """INSERT OR IGNORE INTO dm_route(owner,channel,mode,account,since,automatic)
                    SELECT ?,?,'mail',?,?,1 WHERE NOT EXISTS(SELECT 1 FROM dm_claim WHERE event=?)""",
                    (msg.author.id, msg.channel.id, account, msg.id - 1, msg.id),
                )
                if not bound.rowcount:
                    return False
                active, channel, identity, since = await self.get(msg.author.id)
            if (active, channel, identity) != (mode, msg.channel.id, account) or msg.id <= since:
                return False
        cur = await self.db.execute("INSERT OR IGNORE INTO dm_claim VALUES(?)", (msg.id,))
        return cur.rowcount == 1
