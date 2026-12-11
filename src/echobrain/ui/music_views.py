"""Persistent controls have no user or guild state. Private menus bind both."""

from contextlib import suppress
from functools import partial

import nextcord as nc

from ..i18n import personal, reason, tr
from ..music.tracks import MediaError, Track
from .theme import display, truncate


def button(
    view, action, emoji, label, row, callback, style=nc.ButtonStyle.secondary, disabled=False
):
    suffix = "" if view.timeout is None else ":" + view.id
    item = nc.ui.Button(
        custom_id="eb:mu:" + action + suffix,
        emoji=emoji,
        label=label,
        row=row,
        style=style,
        disabled=disabled,
    )
    item.callback = partial(callback, action)
    view.add_item(item)


async def respond(ix, t, error):
    with suppress(nc.HTTPException, nc.InteractionResponded):
        if not ix.response.is_done():
            key = reason(error) if isinstance(error, MediaError) else "failed"
            await ix.response.send_message(t(key), ephemeral=True)


class MusicView(nc.ui.View):
    def __init__(self, music, locale="zh-TW", repeat="off", shuffle=False):
        super().__init__(timeout=None, prevent_update=False)
        self.music = music
        for key, icon in zip(
            ("previous", "pause", "skip", "repeat", "stop"),
            ("⏮", "⏯", "⏭", "🔂" if repeat == "one" else "🔁", "⏹"),
        ):
            style = (
                nc.ButtonStyle.danger
                if key == "stop"
                else nc.ButtonStyle.success
                if key == "repeat" and repeat != "off"
                else nc.ButtonStyle.secondary
            )
            button(self, key, icon, None, 0, self.click, style)
        for key, icon in zip(
            ("queue", "shuffle", "down", "up", "ai"), ("📜", "🔀", "🔉", "🔊", "✨")
        ):
            label = None if key in ("down", "up") else tr(locale, key)
            style = (
                nc.ButtonStyle.success if key == "shuffle" and shuffle else nc.ButtonStyle.secondary
            )
            button(self, key, icon, label, 1, self.click, style)

    async def click(self, action, ix):
        t = partial(tr, self.music.bot.settings.default)
        try:
            if ix.is_expired():
                return
            t = await personal(self.music.bot, ix)
            player = self.music.require(ix)
            panel = self.music.panels.get(ix.guild_id)
            if panel is None or panel.id != ix.message.id:
                raise MediaError("expired")
            if action == "stop":
                await ix.response.send_message(
                    t("stop_prompt"),
                    view=Confirm(self.music, ix, player, t, "stop"),
                    ephemeral=True,
                )
            elif action == "queue":
                view = Queue(self.music, ix, player, t)
                await ix.response.send_message(view.render(), view=view, ephemeral=True)
            elif action == "ai":
                if self.music.bot.get_cog("AI"):
                    from .mood import Mood

                    await ix.response.send_modal(Mood(self.music, ix, player, t).form())
                else:
                    await ix.response.send_message(t("soon"), ephemeral=True)
            else:
                player.control(action)
                await ix.response.defer()
        except Exception as error:
            await respond(ix, t, error)


class Private(nc.ui.View):
    def __init__(self, music, ix, player, t):
        super().__init__(timeout=90)
        self.music, self.player, self.t = music, player, t
        self.owner, self.guild = ix.user.id, ix.guild_id
        self.channel = player.voice.channel.id
        self.used = False

    def check(self, ix):
        if self.used or self.is_finished() or (ix.user.id, ix.guild_id) != (self.owner, self.guild):
            raise MediaError("expired")
        if (
            self.music.require(ix) is not self.player
            or self.player.voice.channel.id != self.channel
        ):
            raise MediaError("expired")

    async def dispatch(self, action, ix):
        try:
            if ix.is_expired():
                return
            self.check(ix)
            await self.handle(action, ix)
        except Exception as error:
            await respond(ix, self.t, error)

    async def finish(self, ix, content):
        self.used = True
        self.stop()
        await ix.response.edit_message(content=content, view=None)

    def select(self, row, key, options):
        item = nc.ui.StringSelect(
            custom_id=f"eb:mu:{key}:{self.id}", placeholder=self.t(key), options=options, row=row
        )
        item.callback = partial(self.dispatch, key)
        self.add_item(item)


def revision(player):
    s = player.state.snapshot()
    return (s.generation, tuple(e.key for e in s.waiting))


class Confirm(Private):
    def __init__(self, music, ix, player, t, action):
        super().__init__(music, ix, player, t)
        self.version = revision(player)
        button(
            self, "confirm_" + action, None, t("confirm"), 0, self.dispatch, nc.ButtonStyle.danger
        )
        button(self, "cancel", None, t("cancel"), 0, self.dispatch)

    async def handle(self, action, ix):
        if action == "cancel":
            await self.finish(ix, self.t("cancel"))
            return
        if self.version != revision(self.player):
            raise MediaError("expired")
        if action == "confirm_leave":
            self.used = True
            self.stop()
            await ix.response.defer()

            def still_valid():
                if (
                    self.music.require(ix) is not self.player
                    or self.player.voice.channel.id != self.channel
                    or self.version != revision(self.player)
                ):
                    raise MediaError("expired")

            try:
                await self.music.leave(self.guild, self.player, check=still_valid)
                result = self.t("ok")
            except MediaError:
                result = self.t("expired")
            except Exception:
                result = self.t("failed")
            await ix.edit_original_message(content=result, view=None)
        else:
            self.player.control("stop")
            await self.finish(ix, self.t("ok"))


class Queue(Private):
    def __init__(self, *args):
        super().__init__(*args)
        self.page = 0

    def render(self):
        self.clear_items()
        s = self.player.state.snapshot()
        pages = max(1, (len(s.waiting) + 4) // 5)
        self.page = max(0, min(self.page, pages - 1))
        start = self.page * 5
        waiting = s.waiting[start : start + 5]
        lines = [f"**{self.t('queue')}**  {self.page + 1}/{pages}"]
        options = []
        if s.current:
            lines.append(f"▶ {display(s.current.track.title)}")
            options.append(
                nc.SelectOption(
                    label=truncate("▶ " + s.current.track.title, 100), value="c" + s.current.key
                )
            )
        jumps = []
        for i, e in enumerate(waiting, start + 1):
            lines.append(f"{i}. {display(e.track.title)}")
            jumps.append(
                nc.SelectOption(label=truncate(f"{i}. {e.track.title}", 100), value="w" + e.key)
            )
        if jumps:
            self.select(1, "jump", jumps)
        options.extend(jumps)
        if options:
            self.select(2, "remove", options)
        else:
            lines.append(self.t("nothing"))
        button(
            self, "back", "◀", self.t("previous_page"), 0, self.dispatch, disabled=self.page == 0
        )
        button(
            self,
            "next",
            "▶",
            self.t("next_page"),
            0,
            self.dispatch,
            disabled=self.page >= pages - 1,
        )
        return "\n".join(lines)

    async def handle(self, action, ix):
        if action in ("back", "next"):
            self.page += 1 if action == "next" else -1
            await ix.response.edit_message(content=self.render(), view=self)
            return
        value = ix.data["values"][0]
        if action == "remove" and value.startswith("c"):
            action = "remove_current"
        self.player.control(action, value[1:])
        await self.finish(ix, self.t("ok"))


class Results(Private):
    def __init__(self, music, ix, player, t, results):
        super().__init__(music, ix, player, t)
        self.results = {r.video_id: r.title for r in results}
        self.select(
            0,
            "choose",
            [
                nc.SelectOption(
                    label=truncate(r.title, 100),
                    description=truncate(r.channel, 100),
                    value=r.video_id,
                )
                for r in results
            ],
        )

    async def handle(self, action, ix):
        ident = ix.data["values"][0]
        if ident not in self.results:
            raise MediaError("expired")
        self.player.enqueue((Track("youtube", ident, self.results[ident]),))
        await self.finish(ix, self.t("added", count=1))
