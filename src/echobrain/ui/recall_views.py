"""Private search results. Never give note text to a shared workspace or channel."""

from io import BytesIO

import nextcord as nc

from ..lifecycle import managed
from ..models import complete, units
from .binding_views import PrivatePanel
from .forms import Form, button
from .theme import BRAND, IDLE, WARN, display


class RecallView(PrivatePanel):
    def __init__(self, cog, ix, t, results, page=0):
        super().__init__(cog, ix, t)
        self.bot = cog.bot
        self.route = cog.bindings.get(ix.guild_id, "inbox")
        self.results = results
        self.page = page
        n = len(results)
        mid, body, url = results[page]
        mode = "semantic" if cog.encoder and not cog.fallback else "lexical"
        self.embed = nc.Embed(
            title=t("recall"),
            description=display(body, 1800),
            colour=WARN if cog.fallback else BRAND,
        )
        if cog.fallback:
            self.embed.set_footer(text=t("embedding_fallback"))
        self.embed.add_field(name=t("note_source"), value=f"<#{ix.channel.id}>")
        stamp = int(nc.utils.snowflake_time(mid).timestamp())
        self.embed.add_field(name=t("stamp"), value=f"<t:{stamp}:R>")
        self.embed.add_field(name=t("retrieval"), value=t(mode))
        button(self, "back", None, self.click, module="rc", emoji="◀", disabled=page == 0)
        button(self, "page", f"{page + 1}/{n}", self.click, module="rc", disabled=True)
        button(self, "next", None, self.click, module="rc", emoji="▶", disabled=page == n - 1)
        self.add_item(nc.ui.Button(label=t("jump_note"), url=url, emoji="🔗", row=0))
        button(
            self,
            "discuss",
            t("discuss"),
            self.click,
            module="rc",
            emoji="🧠",
            style=nc.ButtonStyle.primary,
            disabled=not self.bot.get_cog("AI"),
        )

    def allowed(self, ix):
        return (
            self.valid(ix)
            and self.route is self.cog.bindings.get(ix.guild_id, "inbox")
            and self.cog.allowed(ix)
        )

    async def current(self, ix, page):
        if not self.allowed(ix):
            return False
        mid, body, _ = self.results[page]
        try:
            live = await ix.channel.fetch_message(mid)
        except nc.HTTPException:
            return False
        rows = await self.cog.db.execute_fetchall(
            "SELECT 1 FROM note WHERE guild=? AND channel=? AND id=? AND body=?",
            (ix.guild_id, ix.channel.id, mid, body),
        )
        return (
            bool(rows)
            and live.content == body
            and not live.author.bot
            and not live.webhook_id
            and self.allowed(ix)
        )

    @managed
    async def click(self, action, ix):
        if not self.allowed(ix):
            return await ix.response.send_message(self.t("denied"), ephemeral=True)
        if action == "discuss":
            if not self.bot.get_cog("AI") or not await self.current(ix, self.page):
                return await ix.response.send_message(self.t("stale"), ephemeral=True)
            return await ix.response.send_modal(
                Form(
                    self.t("discuss"),
                    self.ask,
                    (self.t("note_question", model=self.bot.settings.model), 1000, None),
                    module="rc",
                    action="ask",
                )
            )
        page = self.page + {"next": 1, "back": -1}.get(action, 0)
        if (
            page == self.page
            or not 0 <= page < len(self.results)
            or not await self.current(ix, page)
        ):
            return await ix.response.send_message(self.t("stale"), ephemeral=True)
        view = RecallView(self.cog, ix, self.t, self.results, page)
        self.stop()
        await ix.response.edit_message(embed=view.embed, view=view)

    @managed
    async def ask(self, ix, question):
        await ix.response.defer(ephemeral=True, with_message=True)
        if not question or not self.bot.get_cog("AI") or not await self.current(ix, self.page):
            return await ix.edit_original_message(content=self.t("denied"))
        settings = self.bot.settings
        try:
            response = await complete(
                settings,
                settings.model,
                [
                    {"role": "user", "content": self.results[self.page][1]},
                    {"role": "user", "content": question},
                ],
            )
            if not await self.current(ix, self.page):
                return await ix.edit_original_message(content=self.t("stale"))
            text = response["text"]
            if units(text) > 2000:
                with nc.File(BytesIO(text.encode()), filename="answer.txt") as file:
                    return await ix.edit_original_message(file=file)
            await ix.edit_original_message(content=text, allowed_mentions=nc.AllowedMentions.none())
        except Exception:
            await ix.edit_original_message(content=self.t("failed"))


def empty_result(cog, t):
    text = t("nothing")
    if cog.fallback:
        text += "\n" + t("embedding_fallback")
    return nc.Embed(title=t("recall"), description=text, colour=IDLE)
