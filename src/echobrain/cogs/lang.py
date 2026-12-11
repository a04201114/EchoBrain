from contextlib import suppress
from functools import partial

import nextcord as nc
from nextcord.ext import commands

from ..i18n import option, personal, slash, tr


class Lang(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @slash("lang")
    async def lang(
        self,
        ix: nc.Interaction,
        scope: str = option("scope", ("personal", "server")),
        language: str = option(
            "language", choices={"繁體中文": "zh-TW", "English": "en-US", "日本語": "ja"}
        ),
    ):
        t = partial(tr, self.bot.settings.default)
        try:
            if ix.is_expired():
                return
            await ix.response.defer(ephemeral=True)
            t = await personal(self.bot, ix)
            if scope == "server":
                if not ix.guild or not ix.user.guild_permissions.manage_guild:
                    await ix.edit_original_message(content=t("manager"))
                    return
                await self.bot.storage.languages.set("guild", ix.guild_id, language)
                self.bot.music.refresh(ix.guild_id)
                t = await personal(self.bot, ix)
            elif scope == "personal":
                await self.bot.storage.languages.set("user", ix.user.id, language)
                t = partial(tr, language)
            else:
                raise ValueError
            await ix.edit_original_message(content=t("set", language=language))
        except Exception:
            with suppress(nc.HTTPException):
                if ix.response.is_done():
                    await ix.edit_original_message(content=t("failed"))
