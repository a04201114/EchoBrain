"""Run native Nextcord commands and gateway handlers without a Discord connection."""

import asyncio
import sqlite3
from dataclasses import replace
from importlib.resources import files
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import nextcord as nc
import pytest
from test_discord import control, fake, setup_player
from test_milestone2 import cfg as cfg
from test_milestone2 import interaction, msg, value

from echobrain.bootstrap import application
from echobrain.cogs import ai, dev_bridge
from echobrain.i18n import TEXT, tr
from echobrain.settings import Settings
from echobrain.ui.music_views import MusicView


def target(channel=8, guild=1, user=3, manager=False, kind=nc.TextChannel):
    ix = interaction(kind, user)
    ix.guild_id = ix.guild.id = guild
    ix.guild.default_role = object()
    ix.guild.me = NS(id=99)
    ix.user.guild_permissions.manage_guild = manager
    ix.permissions = NS(view_channel=True, read_message_history=True, manage_guild=manager)
    ch = ix.channel
    ch.id = channel
    ch.permissions_for.return_value.send_messages = True
    ch.permissions_for.side_effect = lambda member: (
        NS(view_channel=False)
        if member is ix.guild.default_role
        else ch.permissions_for.return_value
    )
    if kind is nc.TextChannel:
        ch.overwrites_for.return_value = nc.PermissionOverwrite(view_channel=False)
    ch._overwrites = []
    return ix


async def invoke(cog, name, ix, *args):
    await getattr(cog, name).callback(cog, ix, *args)
    ix.response.defer.assert_awaited_with(ephemeral=True)
    return value(ix)


async def test_command_tree(cfg):
    async with application(cfg) as bot:
        payloads = {c.name: c.get_payload(None) for c in bot.get_all_application_commands()}
        for name, options in {
            "inbox": {},
            "orca": {},
            "ai": {"model": 3, "persona": 3, "auto_chat": 5},
            "music": {"voice_channel": 7},
        }.items():
            root = payloads[name]
            assert root["contexts"] == [0]
            sub = {s["name"]: s for s in root["options"]}
            assert set(sub) == {"bind", "unbind", "status"}
            params = sub["bind"].get("options", [])
            assert {p["name"]: p["type"] for p in params} == options
            assert all(not p.get("required") for p in params)
            assert not sub["unbind"].get("options") and not sub["status"].get("options")
            for spec in [root, *sub.values(), *params]:
                for key, limit in [("name_localizations", 32), ("description_localizations", 100)]:
                    assert set(spec[key]) == set(TEXT)
                    assert all(0 < len(v) <= limit for v in spec[key].values())
        assert payloads["music"]["options"][0]["options"][0]["channel_types"] == [2]
        assert payloads["dotbind"]["contexts"] == [1]
        assert {p["name"] for p in payloads["lang"]["options"]} == {"scope", "language"}
    async with application(replace(cfg, extensions=frozenset())) as bot:
        assert not {"dev", "orca", "ai", "inbox"} & {
            c.name for c in bot.get_all_application_commands()
        }


@pytest.mark.parametrize("bad", ["", "0", "-3", "3.0", "３", " 3", "03", str(2**63)])
def test_bridge_requires_explicit_flag_and_valid_owner(monkeypatch, tmp_path, bad):
    monkeypatch.setenv("DEV_WORKSPACE", str(tmp_path))
    monkeypatch.setenv("OWNER_DISCORD_ID", "3")
    monkeypatch.setenv("ENABLE_DEV_BRIDGE", "true")
    for flag in ("false", "1", "yes", ""):
        monkeypatch.setenv("DEV_BRIDGE_ENABLED", flag)
        assert "dev_bridge" not in Settings.from_env().extensions
    monkeypatch.setenv("DEV_BRIDGE_ENABLED", "true")
    monkeypatch.setenv("OWNER_DISCORD_ID", bad)
    with pytest.raises(ValueError):
        Settings.from_env()


@pytest.mark.parametrize("cog_name", ["Knowledge", "AI", "Music", "DevBridge"])
async def test_runtime_denial(cfg, cog_name):
    async with application(cfg) as bot:
        cog = bot.get_cog(cog_name)
        ix = target(user=9, manager=cog_name == "DevBridge")
        for action in ("bind", "status", "unbind"):
            denied = "denied" if cog_name == "DevBridge" else "manager"
            assert await invoke(cog, action, ix) == tr("en-US", denied)
        ix.user.guild_permissions.manage_guild = True
        assert await invoke(cog, "status", ix) == tr("en-US", denied)
        ix.guild_id = 2
        assert await invoke(cog, "status", ix) == tr(
            "en-US", "channel_required" if cog_name == "AI" else "text_required"
        )
        assert await bot.storage.db.execute_fetchall("SELECT kind FROM binding") == [("inbox",)]


async def test_upgrade_and_inbox_events(cfg, monkeypatch):
    path = cfg.data / "echobrain.sqlite3"
    with sqlite3.connect(path) as db:
        for name in ("001_initial", "002_integrations", "003_direct"):
            db.executescript(
                files("echobrain.storage").joinpath("migrations", name + ".sql").read_text()
            )
        db.execute("INSERT INTO turn VALUES(1,1,8,'old','[]',0,'[]')")
    first, second = target(5), target(8, user=4, manager=True)
    other = target(8, guild=2)
    async with application(cfg) as bot:
        cog = bot.get_cog("Knowledge")
        assert (await bot.get_cog("AI").history((1, 8)))[0].prompt == "old"
        assert await invoke(cog, "status", first) == tr("en-US", "inbox_bound")
        public = target()
        public.channel.permissions_for.side_effect = None
        assert await invoke(cog, "bind", public) == tr("en-US", "inbox_private")
        for ix in (second, other):
            assert await invoke(cog, "bind", ix) == tr("en-US", "inbox_bound")
        await cog.on_message(msg(first, "wrong", 10))
        await cog.on_message(msg(other, "other", 11))
        note = msg(second, "before", 12)
        await cog.on_message(note)
        monkeypatch.setattr(bot, "get_channel", lambda _: second.channel)
        second.channel.fetch_message = AsyncMock(return_value=note)
        event = NS(guild_id=1, channel_id=8, message_id=12, data={"content": "after"})
        note.content = "after"
        await cog.on_raw_message_edit(event)
        assert "after" in await invoke(cog, "recall", second, "after")
        assert (
            second.edit_original_message.await_args.kwargs["view"].children[3].url == note.jump_url
        )
        assert await cog.db.execute_fetchall("SELECT guild,body FROM note ORDER BY id") == [
            (2, "other"),
            (1, "after"),
        ]
        await cog.on_raw_bulk_message_delete(NS(guild_id=2, channel_id=8, message_ids=[12]))
        assert await cog.search("after")
        await cog.on_raw_message_delete(event)
        assert not await cog.search("after")
    async with application(cfg) as bot:
        cog = bot.get_cog("Knowledge")
        assert await invoke(cog, "status", first) == tr("en-US", "inbox_unbound")
        assert await invoke(cog, "unbind", second) == tr("en-US", "inbox_unbound")
    async with application(cfg) as bot:
        cog = bot.get_cog("Knowledge")
        assert await invoke(cog, "recall", first, "wrong") == tr("en-US", "inbox_unbound")
        assert cog.scope(1) is None and cog.scope(2) == (2, 8)
        await cog.on_message(msg(first, "not indexed", 13))
        assert await cog.db.execute_fetchall("SELECT body FROM note") == [("other",)]


@pytest.mark.parametrize("kind", [nc.TextChannel, nc.Thread])
async def test_ai_routes_and_isolation(cfg, monkeypatch, kind):
    complete = AsyncMock(return_value=dict(text="answer", model="Gemini", tokens=1, seconds=1))
    monkeypatch.setattr(ai, "complete", complete)
    ix = target(kind=kind, manager=True, user=7)
    async with application(cfg) as bot:
        cog = bot.get_cog("AI")
        assert await invoke(cog, "status", ix) == tr("en-US", "ai_unbound")
        assert "Ollama" in await invoke(cog, "bind", ix, None, None, None)
        await cog.on_message(msg(ix, "off"))
        complete.assert_not_awaited()
        assert "Gemini" in await invoke(cog, "bind", ix, "Gemini", "kind", True)
        assert "Choose" in await invoke(cog, "bind", ix, "unknown", "bad", False)
        if kind is nc.Thread:
            ix.channel.owner_id = ix.user.id
            assert await invoke(cog, "workspace", ix) == tr("en-US", "shared_active")
        assert await invoke(cog, "status", ix) == tr(
            "en-US", "ai_bound", model="Gemini", persona="kind", auto="On"
        )
    async with application(cfg) as bot:
        cog = bot.get_cog("AI")
        for other in (target(9, kind=kind), target(8, 2, kind=kind)):
            await cog.on_message(msg(other, "ignored"))
        await cog.on_message(msg(ix, "hello"))
        complete.assert_awaited_once()
        assert complete.await_args.args[1:3] == (
            "Gemini",
            [{"role": "system", "content": "kind"}, {"role": "user", "content": "hello"}],
        )
        assert (await cog.history((1, 8)))[0].prompt == "hello"
        ix.user.guild_permissions.manage_guild = False
        ix.message = ix.channel.cache[10]
        await cog.action("retry", ix)
        ix.response.send_message.assert_awaited_with(tr("en-US", "denied"), ephemeral=True)
        ix.user.guild_permissions.manage_guild = True
        assert "Off" in await invoke(cog, "bind", ix, None, None, False)
        await cog.on_message(msg(ix, "off"))
        assert await invoke(cog, "unbind", ix) == tr("en-US", "ai_unbound")
    async with application(cfg) as bot:
        cog = bot.get_cog("AI")
        assert await invoke(cog, "status", ix) == tr("en-US", "ai_unbound")
        await cog.on_message(msg(ix, "ignored"))
        complete.assert_awaited_once()
        assert not await cog.history((1, 8))


@pytest.mark.parametrize("change", ["enable", "model", "permissions"])
async def test_queued_message_skipped_after_ai_scope_change(cfg, monkeypatch, change):
    complete = AsyncMock(return_value=dict(text="answer", model="Ollama", tokens=1, seconds=1))
    monkeypatch.setattr(ai, "complete", complete)
    ix = target()
    async with application(cfg) as bot:
        cog = bot.get_cog("AI")
        await invoke(cog, "bind", ix, "Ollama", None, change != "enable")
        async with cog.locks[1, 8]:
            pending = asyncio.create_task(cog.on_message(msg(ix, "queued")))
            await asyncio.sleep(0)
            if change == "permissions":
                ix.channel.permissions_for.return_value.read_message_history = False
            else:
                route = cog.bindings.get(1, "ai", 8)
                updated = replace(
                    route, auto_chat=True, model="Gemini" if change == "model" else "Ollama"
                )
                await cog.bindings.set(1, "ai", updated, 8)
        await pending
        complete.assert_not_awaited()
        ix.channel.send.assert_not_awaited()
        assert not await cog.history((1, 8))


async def test_recall_repairs_missed_edit_and_invalidates_embedding(cfg):
    ix = target(5)
    async with application(cfg) as bot:
        cog = bot.get_cog("Knowledge")
        await cog.on_message(msg(ix, "before"))
        await cog.db.execute("INSERT INTO note_embedding VALUES(81,'local',X'00')")
        ix.channel.fetch_message = AsyncMock(return_value=msg(ix, "after"))
        await invoke(cog, "recall", ix, "before")
        assert ix.edit_original_message.await_args.kwargs["view"] is None
        assert not await cog.search("before")
        assert not await cog.db.execute_fetchall("SELECT id FROM note_embedding")
        assert "after" in await invoke(cog, "recall", ix, "after")


@pytest.mark.parametrize("change", ["edit", "delete", "rebind", "permission", "stale_response"])
async def test_recall_repair_does_not_overwrite_newer_events(cfg, change):
    ix = target(5)
    async with application(cfg) as bot:
        cog = bot.get_cog("Knowledge")
        await cog.on_message(msg(ix, "original"))

        async def fetch(mid):
            if change in ("edit", "stale_response"):
                await cog.update(mid, "newest")
            elif change == "delete":
                await cog.delete([mid])
            elif change == "rebind":
                await invoke(cog, "bind", target(8))
                await invoke(cog, "bind", target(5))
            else:
                ix.permissions.read_message_history = False
            return msg(ix, "original" if change == "stale_response" else "outdated", mid)

        ix.channel.fetch_message = fetch
        await invoke(cog, "recall", ix, "original")
        rows = await cog.db.execute_fetchall("SELECT body FROM note")
        if change in ("edit", "stale_response"):
            assert rows == [("newest",)]
        else:
            assert rows == ([] if change == "delete" else [("original",)])
        assert ix.edit_original_message.await_args.kwargs.get("view") is None


async def test_recall_removes_deleted_hit(cfg):
    ix = target(5)
    async with application(cfg) as bot:
        cog = bot.get_cog("Knowledge")
        await cog.on_message(msg(ix, "removed"))
        ix.channel.fetch_message = AsyncMock(
            side_effect=nc.NotFound(NS(status=404, reason="Missing"), "gone")
        )
        await invoke(cog, "recall", ix, "removed")
        assert not await cog.search("removed")


async def test_existing_workspace_protected(cfg):
    ix = target(kind=nc.Thread)
    async with application(cfg) as bot:
        cog = bot.get_cog("AI")
        assert await invoke(cog, "workspace", ix) == tr("en-US", "ok")
        original = await cog.workspace_for((1, 8))
        assert await invoke(cog, "bind", ix, "Gemini", "replace", True) == tr(
            "en-US", "personal_active"
        )
        await invoke(cog, "unbind", ix)
        assert await cog.workspace_for((1, 8)) == original
        assert await invoke(cog, "bind", target(5), "Gemini", "private", True) == tr(
            "en-US", "binding_conflict"
        )


async def test_bridge_privacy_routing_restart(cfg, monkeypatch):
    read = AsyncMock(return_value="summary")
    monkeypatch.setattr(dev_bridge, "status", read)
    ix = target()
    grant = NS(id=77, allow=nc.Permissions(view_channel=True).value, is_member=lambda: True)
    async with application(cfg) as bot:
        cog = bot.get_cog("DevBridge")
        assert await invoke(cog, "dev", ix) == tr("en-US", "orca_unbound")
        assert await invoke(cog, "status", ix) == tr("en-US", "orca_unbound")
        ix.channel._overwrites = [grant]
        assert await invoke(cog, "bind", ix) == tr("en-US", "orca_private")
        ix.channel._overwrites = []
        ix.channel.overwrites_for.return_value = nc.PermissionOverwrite()
        assert await invoke(cog, "bind", ix) == tr("en-US", "orca_private")
        ix.channel.overwrites_for.return_value = nc.PermissionOverwrite(view_channel=False)
        assert await invoke(cog, "bind", ix) == tr("en-US", "orca_bound")
        assert await invoke(bot.get_cog("AI"), "bind", ix, None, None, True) == tr(
            "en-US", "binding_conflict"
        )
    async with application(cfg) as bot:
        cog = bot.get_cog("DevBridge")
        for other in (target(9), target(guild=2), target(user=10, manager=True)):
            assert await invoke(cog, "dev", other) != "summary"
        ix.channel._overwrites = [grant]
        assert await invoke(cog, "dev", ix) == tr("en-US", "denied")
        ix.channel._overwrites = []
        ix.permissions.read_message_history = False
        assert await invoke(cog, "dev", ix) == tr("en-US", "denied")
        read.assert_not_awaited()
        ix.permissions.read_message_history = True
        assert await invoke(cog, "dev", ix) == "summary"
        read.assert_awaited_once()

        async def public_during_query(*args):
            ix.channel.permissions_for.side_effect = None
            return "sensitive"

        read.side_effect = public_during_query
        assert await invoke(cog, "dev", ix) == tr("en-US", "denied")
        assert await invoke(cog, "unbind", ix) == tr("en-US", "orca_unbound")
    async with application(cfg) as bot:
        assert await invoke(bot.get_cog("DevBridge"), "dev", target()) == tr(
            "en-US", "orca_unbound"
        )
        assert read.await_count == 2


async def test_bridge_owner_change(cfg):
    async with application(cfg) as bot:
        await invoke(bot.get_cog("DevBridge"), "bind", target())
    async with application(replace(cfg, owner_id=12)) as bot:
        assert await invoke(bot.get_cog("DevBridge"), "status", target(user=12)) == tr(
            "en-US", "orca_unbound"
        )


async def test_music_controls_and_restart(cfg):
    ix = target(manager=True)
    voice = Mock(spec=nc.VoiceChannel, id=4, guild=ix.guild)
    async with application(cfg) as bot:
        music = bot.music
        old = fake()
        setup_player(bot, old)
        assert await invoke(music, "status", ix) == tr("en-US", "music_unbound")
        assert await invoke(
            music, "bind", ix, Mock(spec=nc.VoiceChannel, id=7, guild=ix.guild)
        ) == tr("en-US", "music_busy")
        assert await invoke(
            music, "bind", ix, Mock(spec=nc.VoiceChannel, id=4, guild=NS(id=2))
        ) == tr("en-US", "invalid")
        assert "<#4>" in await invoke(music, "bind", ix, voice)
        old.message.edit.assert_awaited_once_with(view=None)
        assert not music.panels
    async with application(cfg) as bot:
        music = bot.music
        assert "<#8>" in await invoke(music, "status", ix)
        wrong = fake()
        wrong.response.is_done = lambda: True
        assert await invoke(music, "panel", wrong) == tr("en-US", "music_restricted")
        wrong.user.voice.channel.connect.assert_not_awaited()
        wrong.channel.id = 8
        wrong.user.voice.channel.id = 9
        assert await invoke(music, "play", wrong, "song") == tr("en-US", "music_restricted")
        assert await invoke(music, "panel", ix) == tr("en-US", "ok")
        assert music.panels[1] is ix.channel.cache[10]
        wrong = fake()
        wrong.message = music.panels[1]
        await control(MusicView(music), "up")(wrong)
        wrong.response.send_message.assert_awaited_with(
            tr("en-US", "music_restricted"), ephemeral=True
        )
        assert await invoke(music, "panel", fake(2)) == tr("en-US", "ok")
        assert await invoke(music, "unbind", ix) == tr("en-US", "music_unbound")
    async with application(cfg) as bot:
        assert await invoke(bot.music, "panel", fake()) == tr("en-US", "ok")


async def test_lang_scopes_reopen(cfg):
    ix = target(manager=True)
    async with application(cfg) as bot:
        lang = bot.get_cog("Lang")
        await invoke(lang, "lang", ix, "server", "ja")
        await invoke(lang, "lang", ix, "personal", "zh-TW")
        ix.permissions.manage_guild = False
        assert await invoke(lang, "lang", ix, "server", "en-US") == tr("zh-TW", "manager")
    async with application(cfg) as bot:
        languages = bot.storage.languages
        assert await languages.get(1, 9) == "ja"
        assert await languages.get(2, 9, "en-US") == "en-US"
        for g in (1, 2):
            assert await languages.get(g, ix.user.id) == "zh-TW"
