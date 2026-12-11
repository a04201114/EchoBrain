"""Persistent owner DM routing. Route changes share the DM workspace lock."""

import asyncio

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
        or not owner_dm(msg.channel, owner)
        or getattr(msg, "guild", None) is not None
        or getattr(msg, "type", nc.MessageType.default)
        not in (nc.MessageType.default, nc.MessageType.reply)
    ):
        return ""
    text = msg.content.strip()
    if text.startswith(("/", "／", "!", ".", "?")):
        return ""
    return text


class Direct:
    def __init__(self, db):
        self.db = db
        self.lock = asyncio.Lock()

    async def get(self, owner):
        rows = await self.db.execute_fetchall(
            "SELECT mode,channel,account,since FROM dm_route WHERE owner=?", (owner,)
        )
        return tuple(rows[0]) if rows else ("off", None, None, 0)

    async def set(self, ix, mode, account=None):
        await self.db.execute(
            "INSERT OR REPLACE INTO dm_route VALUES(?,?,?,?,?)",
            (ix.user.id, ix.channel.id, mode, account, ix.id),
        )

    async def claim(self, msg, mode, account=None):
        # The gateway can replay a message across a reconnect or a route change.
        # Never deliver a pre-confirmation event to the newly selected service.
        if mode != "explicit":
            active, channel, identity, since = await self.get(msg.author.id)
            if (active, channel, identity) != (mode, msg.channel.id, account) or msg.id <= since:
                return False
        cur = await self.db.execute("INSERT OR IGNORE INTO dm_claim VALUES(?)", (msg.id,))
        return cur.rowcount == 1
