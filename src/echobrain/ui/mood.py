import json

import nextcord as nc

from ..i18n import reason
from ..lifecycle import managed
from ..models import complete
from ..music.sources.youtube import search_youtube
from ..music.tracks import MediaError, Track
from .forms import Form, button
from .music_views import Private
from .theme import BRAND, display


class Mood(Private):
    def __init__(self, music, ix, player, t):
        super().__init__(music, ix, player, t)
        self.bot = music.bot
        self.panel = ix.message.id

    def form(self):
        return Form(
            self.t("ai"),
            self.preview,
            (self.t("mood"), 120, None),
            (self.t("quantity"), 1, "3"),
            module="mu",
            action="mood",
        )

    def check(self, ix):
        super().check(ix)
        if getattr(self.music.panels.get(self.guild), "id", None) != self.panel:
            raise MediaError("expired")

    @managed
    async def preview(self, ix, mood, count):
        await ix.response.defer(ephemeral=True, with_message=True)
        try:
            self.check(ix)
            if count not in ("1", "2", "3", "4", "5") or not mood:
                raise MediaError("invalid")
            settings = self.music.bot.settings
            reply = await complete(
                settings,
                settings.model,
                [
                    {
                        "role": "system",
                        "content": f"Return only a JSON array of {count} distinct song titles with artist, no URLs, no Markdown.",
                    },
                    {"role": "user", "content": mood},
                ],
            )
            songs = json.loads(reply["text"])
            if not isinstance(songs, list) or len(songs) != int(count):
                raise ValueError
            tracks = {}
            for song in songs:
                self.check(ix)
                if not isinstance(song, str) or "://" in song:
                    raise ValueError
                results = await search_youtube(song)
                if results:
                    best = results[0]
                    tracks[best.video_id] = Track("youtube", best.video_id, best.title)
            self.check(ix)
            if not tracks:
                raise MediaError("nothing")
            self.tracks = tracks
            self.select(
                0,
                "pick_tracks",
                [
                    nc.SelectOption(label=display(track.title), value=key)
                    for key, track in tracks.items()
                ],
            )
            self.children[0].max_values = len(tracks)
            button(
                self,
                "add_all",
                self.t("add_all"),
                self.dispatch,
                row=1,
                module="mu",
                style=nc.ButtonStyle.primary,
            )
            card = nc.Embed(
                title=self.t("ai") + " · " + display(mood, 80),
                colour=BRAND,
                description="\n".join(
                    f"{i}. {display(track.title)}" for i, track in enumerate(tracks.values(), 1)
                ),
            )
            await ix.edit_original_message(embed=card, view=self)
        except Exception as e:
            key = reason(e) if isinstance(e, MediaError) else "failed"
            await ix.edit_original_message(content=self.t(key), view=None)

    async def handle(self, action, ix):
        ids = list(self.tracks) if action == "add_all" else ix.data["values"]
        if not ids or len(set(ids)) != len(ids) or not set(ids) <= self.tracks.keys():
            raise MediaError("invalid")
        self.player.enqueue(tuple(self.tracks[k] for k in ids))
        await self.finish(ix, self.t("added", count=len(ids)))
