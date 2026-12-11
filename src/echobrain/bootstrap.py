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
        self.add_view(MusicView(self.music, settings.default))
        for name, cog in {
            "ai": AI,
            "image": Image,
            "dotmail": DotMail,
            "knowledge": Knowledge,
            "dev_bridge": DevBridge,
        }.items():
            if name in settings.extensions:
                self.add_cog(cog(self))


@asynccontextmanager
async def application(settings: Settings):
    if not nc.voice_client.has_dave:
        raise RuntimeError("DAVE unavailable")
    store = await Storage.open(settings.data)
    try:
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
