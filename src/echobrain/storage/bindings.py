"""One bot process owns the database. Keep routing synchronous for Discord UI checks."""

import asyncio
from collections import defaultdict
from dataclasses import astuple, dataclass


@dataclass(frozen=True)
class Binding:
    channel: int
    voice: int | None = None
    owner: int | None = None
    model: str | None = None
    persona: str = ""
    auto_chat: bool = False


class Bindings:
    def __init__(self, db):
        self.db = db
        self.routes = {}
        self.controls = defaultdict(asyncio.Lock)
        self.lock = asyncio.Lock()

    async def load(self, settings):
        if "knowledge" in settings.extensions and settings.inbox_guild:
            # An explicit unbind leaves a NULL destination. Never replace it with .env.
            await self.db.execute(
                "INSERT OR IGNORE INTO binding(guild,kind,channel) VALUES(?,'inbox',?)",
                (settings.inbox_guild, settings.inbox_channel),
            )
        await self.db.execute(
            "DELETE FROM binding WHERE kind='orca' AND owner IS NOT ?", (settings.owner_id,)
        )
        rows = await self.db.execute_fetchall(
            "SELECT guild,kind,slot,channel,voice,owner,model,persona,auto_chat FROM binding "
            "WHERE channel IS NOT NULL"
        )
        self.routes = {(g, k, s): Binding(*fields) for g, k, s, *fields in rows}

    def get(self, guild, kind, slot=0):
        return self.routes.get((guild, kind, slot))

    def conflict(self, guild, kind, slot, channel):
        return any(
            other != (guild, kind, slot) and other[0] == guild and route.channel == channel
            for other, route in self.routes.items()
        )

    async def set(self, guild, kind, binding, slot=0):
        key = guild, kind, slot
        async with self.lock:
            if binding:
                if self.conflict(*key, binding.channel):
                    return False
                await self.db.execute(
                    """INSERT INTO binding VALUES(?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(guild,kind,slot) DO UPDATE SET channel=excluded.channel,
                    voice=excluded.voice, owner=excluded.owner, model=excluded.model,
                    persona=excluded.persona, auto_chat=excluded.auto_chat""",
                    (*key, *astuple(binding)),
                )
                self.routes[key] = binding
            else:
                if kind == "inbox":
                    await self.db.execute(
                        "INSERT OR REPLACE INTO binding(guild,kind) VALUES(?,'inbox')", (guild,)
                    )
                else:
                    await self.db.execute(
                        "DELETE FROM binding WHERE guild=? AND kind=? AND slot=?", key
                    )
                self.routes.pop(key, None)
            return True
