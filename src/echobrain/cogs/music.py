import asyncio
from collections import defaultdict
from contextlib import suppress
from functools import partial
from time import monotonic

import nextcord as nc
from nextcord.ext import commands

from ..i18n import option, personal, reason, slash, tr
from ..music.player import Player
from ..music.sources import parse
from ..music.sources.youtube import search_youtube
from ..music.tracks import MediaError
from ..ui.music_views import Confirm, MusicView, Results
from ..ui.theme import display, panel_embed


def channel(ix):
    voice = getattr(ix.user, "voice", None)
    if not ix.guild or not voice or not voice.channel:
        raise MediaError("join")
    return voice.channel


class Music(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.players = {}
        self.panels = {}
        self.locks = defaultdict(asyncio.Lock)
        self.workers = {}

    def require(self, ix):
        ch = channel(ix)
        p = self.players.get(ix.guild_id)
        if not p or p.closed or not p.voice.is_connected():
            raise MediaError("expired")
        if p.voice.channel.id != ch.id:
            raise MediaError("voice")
        return p

    def refresh(self, guild):
        if p := self.players.get(guild):
            p.changed.set()

    async def connect(self, ix):
        g = ix.guild_id
        async with self.locks[g]:
            ch = channel(ix)
            if g not in self.players:
                voice = ix.guild.voice_client
                if voice and voice.channel.id != ch.id:
                    raise MediaError("voice")
                if voice is None:
                    voice = await ch.connect(timeout=15)
                p = self.players[g] = Player(voice, self.bot.settings.media / str(g))
                self.workers[g] = asyncio.create_task(self.watch(g, p))
            return self.require(ix)

    async def render(self, g, p):
        locale = await self.bot.storage.languages.get(g, default=self.bot.settings.default)
        return dict(
            embed=panel_embed(p, locale),
            view=MusicView(self, locale, p.state.repeat, p.state.shuffle),
        )

    async def publish(self, ix, p, force=False):
        g = ix.guild_id
        async with self.locks[g]:
            if self.require(ix) is not p:
                raise MediaError("expired")
            old = self.panels.get(g)
            if old and not force and old.channel.id == ix.channel.id:
                return
            message = await ix.channel.send(**await self.render(g, p))
            self.panels[g] = message
            if old:
                with suppress(nc.HTTPException):
                    await old.edit(view=None)

    async def watch(self, g, p):
        while not p.closed:
            with suppress(TimeoutError):
                await asyncio.wait_for(p.changed.wait(), 15)
            if p.closed:
                return
            if not p.voice.is_connected() or (
                p.state.current is None and monotonic() - p.idle_since >= 120
            ):
                await self.leave(g, p)
                return
            p.changed.clear()
            message = self.panels.get(g)
            if message:
                try:
                    async with self.locks[g]:
                        if self.panels.get(g) is message and not p.closed:
                            await message.edit(**await self.render(g, p))
                except nc.NotFound:
                    if self.panels.get(g) is message:
                        self.panels.pop(g, None)
                except nc.HTTPException:
                    pass
            await asyncio.sleep(1)

    async def leave(self, g, p, *, check=None):
        async with self.locks[g]:
            if check:
                check()
            if self.players.get(g) is not p:
                return
            self.players.pop(g)
            worker = self.workers.pop(g, None)
            if worker and worker is not asyncio.current_task():
                worker.cancel()
                await asyncio.gather(worker, return_exceptions=True)
            msg = self.panels.pop(g, None)
            try:
                await p.close()
            finally:
                if msg:
                    with suppress(nc.HTTPException):
                        await msg.edit(view=None)

    async def shutdown(self):
        await asyncio.gather(
            *(self.leave(g, p) for g, p in list(self.players.items())), return_exceptions=True
        )

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        g = member.guild.id
        p = self.players.get(g)
        if not p:
            return
        bot_left = member.id == self.bot.user.id and not after.channel
        empty = (
            before.channel
            and p.voice.channel
            and before.channel.id == p.voice.channel.id
            and not any(not m.bot for m in before.channel.members)
        )
        if bot_left or empty:
            await self.leave(g, p)

    @commands.Cog.listener()
    async def on_guild_remove(self, guild):
        if p := self.players.get(guild.id):
            await self.leave(guild.id, p)

    @slash("play")
    async def play(self, ix: nc.Interaction, source: str = option("source", max_length=1000)):
        await self.run(ix, "play", source)

    @slash("panel")
    async def panel(self, ix: nc.Interaction):
        await self.run(ix, "panel")

    @slash("search")
    async def search(self, ix: nc.Interaction, query: str = option("query", max_length=120)):
        await self.run(ix, "search", query)

    @slash("playlist")
    async def playlist(
        self,
        ix: nc.Interaction,
        action: str = option("action", ("save", "load", "list", "delete")),
        name: str = option("name", required=False, default="", max_length=32),
    ):
        await self.run(ix, action, name)

    @slash("leave")
    async def disconnect(self, ix: nc.Interaction):
        await self.run(ix, "leave")

    async def run(self, ix, action, value=""):
        t = partial(tr, self.bot.settings.default)
        try:
            if ix.is_expired():
                return
            await ix.response.defer(ephemeral=True)
            t = await personal(self.bot, ix)
            channel(ix)
            g = ix.guild_id
            repo = self.bot.storage.playlists
            if g in self.players:
                self.require(ix)
            tracks = ()
            if action == "play":
                tracks = (parse(value, self.bot.settings.media / str(g)),)
            elif action == "load":
                tracks = await repo.load(g, value)
            if action in ("leave", "save", "delete"):
                p = self.require(ix)
            else:
                p = await self.connect(ix)
            content = t("ok")
            view = None
            if tracks or action in ("panel", "search"):
                await self.publish(ix, p, force=action == "panel")
                if self.require(ix) is not p:
                    raise MediaError("expired")
            if tracks:
                p.enqueue(tracks)
                content = t("added", count=len(tracks))
            elif action == "search":
                results = await search_youtube(value)
                if self.require(ix) is not p:
                    raise MediaError("expired")
                content = t("choose") if results else t("nothing")
                if results:
                    view = Results(self, ix, p, t, results)
            elif action == "leave":
                content = t("leave_prompt")
                view = Confirm(self, ix, p, t, "leave")
            elif action == "save":
                s = p.state
                await repo.save(g, value, ((s.current,) if s.current else ()) + s.waiting)
            elif action == "delete":
                if not ix.user.guild_permissions.manage_guild:
                    raise MediaError("manager")
                await repo.delete(g, value)
            elif action == "list":
                names = await repo.names(g)
                content = "\n".join(display(n) for n in names) or t("nothing")
            await ix.edit_original_message(content=content, view=view)
        except Exception as error:
            with suppress(nc.HTTPException):
                if ix.response.is_done():
                    await ix.edit_original_message(
                        content=t(reason(error) if isinstance(error, MediaError) else "failed"),
                        view=None,
                    )
