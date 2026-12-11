import asyncio

import nextcord as nc
from nextcord.ext import commands

from ..i18n import option, personal, slash
from ..lifecycle import managed
from ..settings import LANGUAGES
from ..ui.binding_views import LANGUAGE_NAMES, LanguageView
from .bindings import manager


class Lang(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.lock = asyncio.Lock()

    @slash("lang")
    async def lang(
        self,
        ix: nc.Interaction,
        scope: str = option("scope", ("personal", "server"), required=False, default=None),
        language: str = option("language", choices=LANGUAGE_NAMES, required=False, default=None),
    ):
        await self.change(ix, scope, language)

    async def preferences(self, ix):
        repo = self.bot.storage.languages
        return await repo.get(None, ix.user.id, None), await repo.get(ix.guild_id, default=None)

    @managed
    async def change(self, ix, scope, language, panel=None):
        if ix.is_expired():
            return
        if panel is None:
            await ix.response.defer(ephemeral=True)
        async with self.lock:
            t = await personal(self.bot, ix)

            async def reject(key):
                if panel is not None:
                    return await ix.response.send_message(t(key), ephemeral=True)
                return await ix.edit_original_message(content=t(key))

            if not ix.guild or ix.guild.id != ix.guild_id or getattr(ix.user, "bot", False):
                return await reject("denied")
            if panel and (not panel.valid(ix) or panel.preferences != await self.preferences(ix)):
                return await reject("stale")
            if scope == "server" and not manager(ix):
                return await reject("manager")
            if scope is not None or language is not None:
                if scope not in ("server", "personal") or language not in LANGUAGES:
                    return await reject("lang_pair")
                if scope == "server":
                    await self.bot.storage.languages.set("guild", ix.guild_id, language)
                    self.bot.music.refresh(ix.guild_id)
                else:
                    await self.bot.storage.languages.set("user", ix.user.id, language)
                t = await personal(self.bot, ix)
            view = LanguageView(self, ix, t, *await self.preferences(ix), manager(ix))
            view.embed.description = t("set", language=language) if language else t("lang_desc")
            if panel:
                panel.stop()
                return await ix.response.edit_message(embed=view.embed, view=view)
            await ix.edit_original_message(embed=view.embed, view=view)
