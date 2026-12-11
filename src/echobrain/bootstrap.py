import asyncio
from contextlib import asynccontextmanager

import nextcord as nc
from nextcord.ext import commands

from .cogs.ai import AI
from .cogs.dev_bridge import DevBridge
from .cogs.dotmail import DotMail
from .cogs.image import Image
from .cogs.knowledge import Knowledge
from .cogs.lang import Lang
from .cogs.music import Music
from .settings import Settings
from .storage.repositories import Storage
from .ui.music_views import MusicView


class EchoBrain(commands.Bot):
    def __init__(self, settings: Settings, storage: Storage):
        intents = nc.Intents.none()
        intents.guilds = True
        intents.voice_states = True
        intents.guild_messages = intents.message_content = bool(
            settings.extensions & {"ai", "knowledge"}
        )
        intents.dm_messages = bool(settings.extensions & {"ai", "dotmail"})
        super().__init__(
            intents=intents,
            allowed_mentions=nc.AllowedMentions.none(),
            help_command=None,
            rollout_delete_unknown=False,
        )
        self.settings = settings
        self.stopping = False
        self.inflight = set()
        self.storage = storage
        self.music = Music(self)
        self.add_cog(Lang(self))
        self.add_cog(self.music)
        for name, cog in {
            "ai": AI,
            "image": Image,
            "dotmail": DotMail,
            "knowledge": Knowledge,
            "dev_bridge": DevBridge,
        }.items():
            if name in settings.extensions:
                self.add_cog(cog(self))
        self.add_view(MusicView(self.music, settings.default))
        self.add_listener(self.legacy_control, "on_interaction")

    async def legacy_control(self, ix):
        # Cards sent before UI v2 used the view class name in persistent IDs.
        # Only dispatch their original actions, through the same authorization checks.
        if ix.type != nc.InteractionType.component:
            return
        prefix, _, action = ix.data["custom_id"].rpartition(":")
        if prefix == "eb:Card" and action in ("model", "role", "export", "clear", "archive"):
            cog = self.get_cog("AI")
        elif prefix == "eb:Reply" and action in ("retry", "back", "next", "copy", "other"):
            cog = self.get_cog("AI")
        elif prefix == "eb:Actions" and action in ("quick", "done", "later"):
            cog = self.get_cog("DotMail")
        else:
            return
        if cog:
            await cog.action(action, ix)


@asynccontextmanager
async def application(settings: Settings):
    if not nc.voice_client.has_dave:
        raise RuntimeError("DAVE unavailable")
    store = await Storage.open(settings.data)
    try:
        await store.bindings.load(settings)
        bot = EchoBrain(settings, store)
        try:
            mail = bot.get_cog("DotMail")
            await store.db.execute(
                """DELETE FROM dm_route WHERE owner IS NOT ? OR
                (mode='mail' AND account IS NOT ?)""",
                (settings.owner_id, mail.identity if mail else None),
            )
            yield bot
        finally:
            bot.stopping = True
            if mail := bot.get_cog("DotMail"):
                await mail.shutdown()
            callbacks = list(bot.inflight)
            for task in callbacks:
                task.cancel()
            await asyncio.gather(*callbacks, return_exceptions=True)
            await bot.music.shutdown()
            await bot.close()
    finally:
        await store.close()
