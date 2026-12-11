"""Short-lived settings panels. Re-enter the same guards as the slash commands."""

from functools import partial

import nextcord as nc

from .forms import Form, button, component_id, select
from .theme import IDLE, INFO, SUCCESS, WARN

LANGUAGE_NAMES = {"繁體中文": "zh-TW", "English": "en-US", "日本語": "ja"}


class PrivatePanel(nc.ui.View):
    def __init__(self, cog, ix, t):
        super().__init__(timeout=180)
        self.cog, self.t = cog, t
        self.origin = ix.user.id, ix.guild_id, ix.channel.id

    def valid(self, ix):
        return (
            not self.is_finished()
            and not ix.is_expired()
            and self.origin == (ix.user.id, ix.guild_id, ix.channel.id)
        )


class BindingView(PrivatePanel):
    def __init__(self, cog, ix, t, kind, route, text, warning=False, blocked=False):
        super().__init__(cog, ix, t)
        self.route = route
        self.kind = kind
        here = bool(route and route.channel == ix.channel.id)
        active = here or (kind == "music" and route is not None)
        self.embed = nc.Embed(
            title=t("ai_command" if kind == "ai" else kind),
            description=text,
            colour=WARN if warning else SUCCESS if active else IDLE,
        )
        button(
            self,
            "bind",
            t("bind_here"),
            self.click,
            module="bind",
            emoji="📌",
            style=nc.ButtonStyle.primary,
            disabled=here or blocked,
        )
        button(
            self,
            "unbind",
            t("unbind"),
            self.click,
            module="bind",
            emoji="🔓",
            style=nc.ButtonStyle.danger,
            disabled=not here,
        )
        button(self, "refresh", t("refresh"), self.click, module="bind", emoji="🔄")
        if kind == "ai":
            button(
                self,
                "auto_chat",
                t("auto_reply"),
                self.click,
                module="bind",
                emoji="🤖",
                style=nc.ButtonStyle.success
                if here and route.auto_chat
                else nc.ButtonStyle.secondary,
                disabled=not here or blocked,
            )
            button(
                self,
                "persona",
                t("persona"),
                self.click,
                module="bind",
                emoji="🎭",
                disabled=not here or blocked,
            )
            select(
                self,
                "model",
                t("model"),
                cog.bot.settings.models,
                self.click,
                module="bind",
                current=route.model if here else None,
                disabled=not here or blocked,
            )
        if kind == "music":
            button(
                self,
                "any_voice",
                t("any_voice"),
                self.click,
                module="bind",
                emoji="🔊",
                disabled=not here or not route.voice,
            )
            voice = nc.ui.ChannelSelect(
                custom_id=component_id(self, "bind", "voice"),
                placeholder=t("voice_channel"),
                channel_types=[nc.ChannelType.voice],
                row=1,
                disabled=not here,
            )
            voice.callback = partial(self.click, "voice")
            self.add_item(voice)

    async def click(self, action, ix, persona=None):
        await self.cog.configure(ix, action, panel=self, persona_input=persona)

    def update(self, ix, action, persona):
        if action == "refresh":
            return "status", ()
        if action == "unbind":
            return action, ()
        if action == "bind":
            if self.kind == "music" and self.route and self.route.voice:
                voice = ix.guild.get_channel(self.route.voice)
                if not voice:
                    raise ValueError
                return action, (voice,)
            return action, ()
        if action == "auto_chat":
            return "bind", (None, None, not self.route.auto_chat)
        if action == "persona":
            return "bind", (None, persona, None)
        if action == "any_voice":
            return "bind", (None,)
        (value,) = ix.data["values"]
        if action == "model":
            return "bind", (value, None, None)
        if action == "voice":
            voice = ix.guild.get_channel(int(value))
            if isinstance(voice, nc.VoiceChannel) and voice.guild.id == ix.guild_id:
                return "bind", (voice,)
        raise ValueError

    def form(self):
        return Form(
            self.t("persona"),
            partial(self.click, "persona"),
            (self.t("persona"), 1000, self.route.persona),
            module="bind",
            action="persona",
            required=False,
        )


class LanguageView(PrivatePanel):
    def __init__(self, cog, ix, t, personal, server, can_manage):
        super().__init__(cog, ix, t)
        self.preferences = (personal, server)
        self.embed = nc.Embed(title=t("lang"), colour=INFO)
        for row, (scope, current) in enumerate(zip(("personal", "server"), self.preferences)):
            self.embed.add_field(name=t(scope), value=current or t("standard"))
            item = nc.ui.StringSelect(
                placeholder=t(scope),
                row=row,
                disabled=scope == "server" and not can_manage,
                custom_id=component_id(self, "bind", scope),
                options=[
                    nc.SelectOption(label=label, value=code, default=code == current)
                    for label, code in LANGUAGE_NAMES.items()
                ],
            )
            item.callback = partial(self.click, scope)
            self.add_item(item)

    async def click(self, scope, ix):
        await self.cog.change(ix, scope, ix.data["values"][0], panel=self)
