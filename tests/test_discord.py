import asyncio
from functools import partial
from string import Formatter
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import nextcord as nc
import pytest

from echobrain.bootstrap import Settings, application
from echobrain.i18n import TEXT, tr
from echobrain.music.player import Player
from echobrain.music.sources.youtube import SearchResult
from echobrain.music.tracks import Track
from echobrain.ui import theme
from echobrain.ui.music_views import Results


def test_translations():
    assert set(TEXT) == {"zh-TW", "ja", "en-US"}

    def signatures(d):
        return {k: sorted(f for _, f, _, _ in Formatter().parse(v) if f) for k, v in d.items()}

    for obj in TEXT.values():
        assert signatures(obj) == signatures(TEXT["ja"])
        assert all(obj.values())


@pytest.fixture
async def bot(tmp_path):
    async with application(Settings(tmp_path, tmp_path / "media")) as b:
        yield b


def fake(g=1, user=3, ch=4, manager=False):
    channel = NS(id=ch)
    channel.connect = AsyncMock(return_value=Mock(channel=channel, disconnect=AsyncMock()))
    response = NS(
        is_done=lambda: False, send_message=AsyncMock(), defer=AsyncMock(), edit_message=AsyncMock()
    )
    ix = NS(
        guild_id=g,
        guild=NS(id=g, voice_client=None),
        user=NS(id=user, voice=NS(channel=channel), guild_permissions=NS(manage_guild=manager)),
        channel=NS(id=g, send=AsyncMock()),
        message=NS(id=g, edit=AsyncMock()),
        is_expired=lambda: False,
        response=response,
        edit_original_message=AsyncMock(),
        data={},
    )
    ix.message.channel = ix.channel
    ix.channel.send.return_value = ix.message
    return ix


def setup_player(bot, ix):
    voice = Mock(channel=ix.user.voice.channel, disconnect=AsyncMock())
    p = Player(voice, bot.settings.media / str(ix.guild_id))
    bot.music.players[ix.guild_id] = p
    bot.music.panels[ix.guild_id] = ix.message
    for i in range(9):
        p.state.add(Track("local", "t" + str(i), "track" + str(i)))
    generation, _ = p.state.take()
    p.state.mark_started(generation, "Test", 90)
    return p


def control(view, action):
    return next(i for i in view.children if i.custom_id.split(":")[2] == action).callback


def main_view(bot):
    return next(iter(bot.all_views))


async def test_registration(bot):
    assert nc.voice_client.has_dave
    commands = bot.get_all_application_commands()
    assert {c.name for c in commands} == {
        "lang",
        "music",
        "play",
        "panel",
        "search",
        "playlist",
        "leave",
    }
    for cmd in commands:
        payload = cmd.get_payload(None)
        for spec in [payload, *payload.get("options", [])]:
            for key in ("name_localizations", "description_localizations"):
                assert set(spec[key]) == set(TEXT)
    view = main_view(bot)
    assert view.is_persistent() and view.timeout is None
    assert [i.custom_id for i in view.children] == [
        "eb:mu:" + a
        for a in (
            "previous",
            "pause",
            "skip",
            "repeat",
            "stop",
            "queue",
            "shuffle",
            "down",
            "up",
            "ai",
        )
    ]
    assert [i.row for i in view.children] == [0] * 5 + [1] * 5
    assert [str(i.emoji) for i in view.children] == [
        "⏮",
        "⏸️",
        "⏭",
        "🔁",
        "⏹",
        "📜",
        "🔀",
        "🔉",
        "🔊",
        "✨",
    ]
    assert [i.label or None for i in view.children] == [None] * 5 + [
        "佇列",
        None,
        None,
        None,
        "AI 氛圍",
    ]
    assert all("label" not in item for item in view.to_components()[0]["components"])


async def test_lang_and_shared_panel(bot):
    ix = fake()
    p = setup_player(bot, ix)
    cog = bot.get_cog("Lang")
    await cog.lang.callback(cog, ix, "server", "en-US")
    assert ix.edit_original_message.await_args.kwargs["content"] == tr("zh-TW", "manager")
    assert await bot.storage.languages.get(1) == "zh-TW"
    ix.user.guild_permissions.manage_guild = True
    await cog.lang.callback(cog, ix, "server", "en-US")
    await cog.lang.callback(cog, ix, "personal", "ja")
    shared = await bot.music.render(1, p)
    assert shared["view"].children[5].label == "Queue"
    assert "<t:" in shared["embed"].description
    assert shared["embed"].color.value == theme.PLAYING
    await control(main_view(bot), "ai")(ix)
    assert ix.response.send_message.await_args.args == (tr("ja", "soon"),)
    assert ix.response.send_message.await_args.kwargs["ephemeral"]
    await control(main_view(bot), "pause")(ix)
    paused = theme.panel_embed(p, "ja")
    assert "<t:" not in paused.description and paused.color.value == theme.PAUSED
    assert theme.progress(1, 2) == "━━━━━━━●────────"
    assert theme.truncate("abc", 2) == "a…" and theme.truncate("abc", 0) == ""


async def test_two_guilds_and_permissions(bot):
    a, b = fake(), fake(2)
    p, q = setup_player(bot, a), setup_player(bot, b)
    view = main_view(bot)
    for action in ("pause", "repeat", "shuffle", "down"):
        wrong = fake(ch=99)
        await control(view, action)(wrong)
        assert wrong.response.send_message.await_args.kwargs["ephemeral"]
        await control(view, action)(a)
    assert p.state.snapshot().paused and not q.state.snapshot().paused
    assert p.volume == 90 and q.volume == 100 and p.state.shuffle and not q.state.shuffle
    assert p.state.repeat == "one" and q.state.repeat == "off"
    assert str((await bot.music.render(1, p))["view"].children[3].emoji) == "🔂"
    expired = fake()
    expired.is_expired = lambda: True
    await control(view, "up")(expired)
    old = fake()
    old.message.id = 100
    await control(view, "up")(old)
    assert p.volume == 90
    await control(view, "up")(a)
    assert p.volume == 100


async def test_stop_confirmation_stale_and_wrong_voice(bot):
    ix = fake()
    p = setup_player(bot, ix)

    async def prompt():
        await control(main_view(bot), "stop")(ix)
        args = ix.response.send_message.await_args.kwargs
        assert args["ephemeral"] and p.state.current
        return args["view"]

    first = await prompt()
    await control(first, "confirm_stop")(fake(ch=7))
    await control(first, "confirm_stop")(fake(user=8))
    assert p.state.current
    p.state.add(Track("local", "x", "x"))
    await control(first, "confirm_stop")(ix)
    assert p.state.current
    second = await prompt()
    assert first.children[0].custom_id != second.children[0].custom_id
    await control(second, "confirm_stop")(ix)
    assert not p.state.current and not p.state.waiting
    assert second.is_finished()


async def test_queue_pages_recheck(bot):
    ix = fake()
    p = setup_player(bot, ix)
    await control(main_view(bot), "queue")(ix)
    args = ix.response.send_message.await_args.kwargs
    assert args["ephemeral"]
    menu = args["view"]
    await control(menu, "next")(fake(ch=8))
    assert menu.page == 0
    await control(menu, "next")(ix)
    assert "2/2" in ix.response.edit_message.await_args.kwargs["embed"].title
    remove = next(i for i in menu.children if i.row == 2)
    ix.data = {"values": [remove.options[1].value]}
    await remove.callback(ix)
    assert len(p.state.waiting) == 7
    await remove.callback(ix)
    assert len(p.state.waiting) == 7


async def test_search_choice(bot):
    ix = fake()
    p = setup_player(bot, ix)
    view = Results(
        bot.music, ix, p, partial(tr, "ja"), [SearchResult("synthetic01", "title", "channel")]
    )
    ix.data = {"values": ["synthetic01"]}
    p.voice.channel = NS(id=9)
    await view.children[0].callback(ix)
    assert len(p.state.waiting) == 8
    p.voice.channel = ix.user.voice.channel
    await view.children[0].callback(ix)
    assert p.state.waiting[-1].value == "synthetic01"
    await view.children[0].callback(ix)
    assert len(p.state.waiting) == 9


async def test_panel_and_leave(bot):
    ix = fake()
    await bot.music.panel.callback(bot.music, ix)
    ix.channel.send.assert_awaited_once()
    p = bot.music.players[1]
    await bot.music.disconnect.callback(bot.music, ix)
    confirm = ix.edit_original_message.await_args.kwargs["view"]
    await control(confirm, "confirm_leave")(fake(ch=10))
    assert not p.closed
    await control(confirm, "confirm_leave")(ix)
    assert p.closed and not bot.music.panels and not bot.music.workers
    p.voice.disconnect.assert_awaited_once_with(force=True)


async def test_invalid_play_before_join(bot):
    ix = fake()
    ix.response.is_done = lambda: True
    await bot.music.play.callback(bot.music, ix, "../bad")
    ix.user.voice.channel.connect.assert_not_awaited()
    assert ix.edit_original_message.await_args.kwargs["content"] == tr("zh-TW", "invalid")


async def test_playlist_management_without_connecting(bot):
    ix = fake(manager=True)
    ix.response.is_done = lambda: True
    music = bot.music
    await bot.storage.playlists.save(1, "demo", (Track("local", "tone", "tone"),))
    await music.playlist.callback(music, ix, "list", "")
    assert ix.edit_original_message.await_args.kwargs["content"] == "demo"
    ix.permissions = NS(manage_guild=False)
    await music.playlist.callback(music, ix, "delete", "demo")
    assert ix.edit_original_message.await_args.kwargs["content"] == tr("zh-TW", "manager")
    assert await bot.storage.playlists.names(1) == ("demo",)
    ix.permissions.manage_guild = True
    await music.playlist.callback(music, ix, "delete", "demo")
    assert not await bot.storage.playlists.names(1)
    ix.user.voice.channel.connect.assert_not_awaited()
    assert not music.players and not music.workers


async def test_shutdown_drains_music_search(tmp_path, monkeypatch):
    started = asyncio.Event()

    async def blocked(query):
        started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr("echobrain.cogs.music.search_youtube", blocked)
    async with application(Settings(tmp_path)) as bot:
        ix = fake()
        setup_player(bot, ix)
        task = asyncio.create_task(bot.music.search.callback(bot.music, ix, "song"))
        await asyncio.wait_for(started.wait(), 2)
    assert task.cancelled() and not bot.inflight
    assert not bot.music.players and not bot.music.workers


async def test_last_listener_departure_is_guild_scoped(bot):
    ix = fake()
    p = setup_player(bot, ix)
    q = setup_player(bot, fake(2))
    bot._connection.user = NS(id=77)
    member = NS(id=3, guild=ix.guild)
    before = NS(channel=NS(id=4, members=[NS(bot=True), NS(bot=False)]))
    await bot.music.on_voice_state_update(member, before, NS(channel=None))
    assert not p.closed
    before.channel.members.pop()
    await bot.music.on_voice_state_update(member, before, NS(channel=None))
    assert p.closed and not q.closed
    assert set(bot.music.players) == {2}


async def test_changed_queue_during_leave_confirmation(bot):
    ix = fake()
    p = setup_player(bot, ix)
    await bot.music.disconnect.callback(bot.music, ix)
    confirm = ix.edit_original_message.await_args.kwargs["view"]

    async def changed():
        p.state.add(Track("local", "changed", "changed"))

    ix.response.defer = changed
    await control(confirm, "confirm_leave")(ix)
    assert not p.closed
    assert ix.edit_original_message.await_args.kwargs["content"] == tr("zh-TW", "expired")
