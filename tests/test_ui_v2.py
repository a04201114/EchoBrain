"""Exercise native components and modal submissions with temporary SQLite storage."""

from dataclasses import replace
from functools import partial
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import nextcord as nc
import pytest
from test_bindings import invoke, target
from test_discord import control, fake, setup_player
from test_milestone2 import cfg as cfg
from test_milestone2 import interaction, msg, submit, value

from echobrain.bootstrap import application
from echobrain.cogs import ai, dotmail, image
from echobrain.i18n import tr
from echobrain.ui import recall_views, theme
from echobrain.ui.music_views import MusicView

t = partial(tr, "en-US")


def result(ix, edit=False):
    call = ix.response.edit_message if edit else ix.edit_original_message
    args = call.await_args.kwargs
    return args["embed"], args["view"]


def ids(view, module):
    for item in view.children:
        if getattr(item, "url", None):
            continue
        parts = item.custom_id.split(":")
        assert parts[:2] == ["eb", module]
        assert parts[3:] == ([] if view.timeout is None else [view.id])
    assert all(len(r["components"]) <= 5 for r in view.to_components())


async def status(bot, cog_name, ix):
    await invoke(bot.get_cog(cog_name), "status", ix)
    embed, view = result(ix)
    ids(view, "bind")
    return embed, view


@pytest.mark.parametrize("name", ["Knowledge", "AI", "Music", "DevBridge"])
async def test_binding_lifecycle(cfg, name):
    async with application(cfg) as bot:
        ix = target(manager=True)
        embed, view = await status(bot, name, ix)
        assert embed.colour.value == theme.IDLE
        first = view.children[:3]
        assert [str(b.emoji) for b in first] == ["📌", "🔓", "🔄"]
        assert [b.style for b in first] == [
            nc.ButtonStyle.primary,
            nc.ButtonStyle.danger,
            nc.ButtonStyle.secondary,
        ]
        assert [b.disabled for b in first] == [False, True, False]
        for other in (
            target(user=4, manager=True),
            target(guild=2, manager=True),
            target(channel=77, manager=True),
        ):
            await first[0].callback(other)
            assert other.response.send_message.await_args.kwargs["ephemeral"]
        await first[0].callback(ix)
        embed, bound = result(ix, True)
        assert view.is_finished() and embed.colour.value == theme.SUCCESS
        assert bound.children[0].disabled and not bound.children[1].disabled
        await control(bound, "refresh")(ix)
        embed, refreshed = result(ix, True)
        assert bound.is_finished() and embed.colour.value == theme.SUCCESS
        await control(bound, "unbind")(ix)
        ix.response.send_message.assert_awaited_with(t("stale"), ephemeral=True)
        await control(refreshed, "unbind")(ix)
        assert result(ix, True)[0].colour.value == theme.IDLE


@pytest.mark.parametrize("name", ["Knowledge", "DevBridge"])
async def test_private_binding_rechecks_permissions(cfg, name):
    async with application(cfg) as bot:
        ix = target()
        _, view = await status(bot, name, ix)
        ix.channel.permissions_for.side_effect = None
        await control(view, "bind")(ix)
        embed, blocked = result(ix, True)
        assert embed.colour.value == theme.WARN and blocked.children[0].disabled
        await control(blocked, "bind")(ix)
        ix.response.send_message.assert_awaited_with(t("denied"), ephemeral=True)
        assert all(route.channel != 8 for route in bot.storage.bindings.routes.values())


async def test_ai_panel_and_stale_modal(cfg):
    ix = target(user=8, manager=True)
    async with application(cfg) as bot:
        _, empty = await status(bot, "AI", ix)
        assert all(item.disabled for item in empty.children[3:])
        await control(empty, "bind")(ix)
        _, view = result(ix, True)
        assert view.children[5].options[0].default
        ix.data = {"values": ["Gemini"]}
        await control(view, "model")(ix)
        _, view = result(ix, True)
        assert view.children[5].options[1].default
        await control(view, "auto_chat")(ix)
        _, view = result(ix, True)
        await control(view, "persona")(ix)
        modal = ix.response.send_modal.await_args.args[0]
        assert modal.custom_id == f"eb:bind:persona:{modal.id}"
        await submit(modal, "kind").callback(ix)
        _, view = result(ix, True)
        route = bot.storage.bindings.get(1, "ai", 8)
        assert (route.model, route.persona, route.auto_chat) == ("Gemini", "kind", True)
        await control(view, "persona")(ix)
        stale = ix.response.send_modal.await_args.args[0]
        ix.user.guild_permissions.manage_guild = False
        await control(view, "unbind")(ix)
        ix.response.send_message.assert_awaited_with(t("manager"), ephemeral=True)
        ix.user.guild_permissions.manage_guild = True
        await invoke(bot.get_cog("AI"), "unbind", ix)
        await submit(stale, "changed").callback(ix)
        ix.response.send_message.assert_awaited_with(t("stale"), ephemeral=True)
        assert bot.storage.bindings.get(1, "ai", 8) is None


async def test_voice_select_and_move(cfg):
    ix = target(manager=True)
    async with application(cfg) as bot:
        _, view = await status(bot, "Music", ix)
        assert view.children[4].disabled
        await control(view, "bind")(ix)
        _, view = result(ix, True)
        select = view.children[4]
        assert isinstance(select, nc.ui.ChannelSelect) and not select.disabled
        assert view.children[3].disabled
        ix.data = {"values": ["4"]}
        ix.guild.get_channel = Mock(return_value=Mock(spec=nc.VoiceChannel, id=4, guild=NS(id=2)))
        await select.callback(ix)
        ix.response.send_message.assert_awaited_with(t("invalid"), ephemeral=True)
        ix.guild.get_channel.return_value.guild = ix.guild
        await select.callback(ix)
        _, view = result(ix, True)
        assert bot.storage.bindings.get(1, "music").voice == 4
        p = setup_player(bot, ix)
        bot._connection.user = NS(id=77)
        await bot.music.on_voice_state_update(
            NS(id=77, guild=ix.guild), NS(channel=None), NS(channel=NS(id=9))
        )
        assert p.closed
    async with application(cfg) as bot:
        _, view = await status(bot, "Music", ix)
        assert not view.children[3].disabled
        await control(view, "any_voice")(ix)
        assert bot.storage.bindings.get(1, "music").voice is None


async def test_language_selects(cfg):
    async with application(cfg) as bot:
        ix = target(user=8)
        cog = bot.get_cog("Lang")
        await invoke(cog, "lang", ix, None, None)
        embed, view = result(ix)
        ids(view, "bind")
        assert embed.colour.value == theme.INFO and view.children[1].disabled
        ix.data = {"values": ["ja"]}
        await view.children[1].callback(ix)
        ix.response.send_message.assert_awaited_with(t("manager"), ephemeral=True)
        await view.children[0].callback(ix)
        assert result(ix, True)[1].children[0].options[2].default
        ix = target(user=7, manager=True)
        await invoke(cog, "lang", ix, None, None)
        _, view = result(ix)
        ix.data = {"values": ["en-US"]}
        await view.children[1].callback(ix)
        assert result(ix, True)[1].children[1].options[1].default
        assert await bot.storage.languages.get(1, 8) == "ja"
        assert await bot.storage.languages.get(1, 7) == "en-US"


async def notes(bot, ix, count):
    cog = bot.get_cog("Knowledge")
    cache = {mid: msg(ix, f"note {mid}", mid) for mid in range(1, count + 1)}
    ix.channel.fetch_message = AsyncMock(side_effect=cache.__getitem__)
    for note in cache.values():
        await cog.on_message(note)
    await invoke(cog, "recall", ix, "note")
    return cache


async def test_private_paging_and_discussion(cfg, monkeypatch):
    complete = AsyncMock(return_value={"text": "private reply"})
    monkeypatch.setattr(recall_views, "complete", complete)
    async with application(cfg) as bot:
        ix = target(5)
        await notes(bot, ix, 0)
        embed, view = result(ix)
        assert embed.colour.value == theme.IDLE and view is None
        cache = await notes(bot, ix, 6)
        embed, view = result(ix)
        assert embed.colour.value == theme.BRAND
        ids(view, "rc")
        assert len(embed.fields) == 3 and all(field.inline for field in embed.fields)
        assert embed.fields[0].value == "<#5>" and embed.fields[1].value.endswith(":R>")
        assert len(view.children) == 5 and all(b.row == 0 for b in view.children)
        back, counter, nxt, link, discuss = view.children
        assert back.disabled and counter.disabled and counter.label == "1/5"
        assert not back.label and not nxt.label and link.style == nc.ButtonStyle.link
        assert discuss.style == nc.ButtonStyle.primary
        assert link.url == cache[view.results[0][0]].jump_url
        other = target(5, user=99)
        await discuss.callback(other)
        other.response.send_message.assert_awaited_with(t("denied"), ephemeral=True)
        await nxt.callback(ix)
        embed, second = result(ix, True)
        assert second.children[1].label == "2/5" and view.is_finished()
        await second.children[-1].callback(ix)
        modal = ix.response.send_modal.await_args.args[0]
        await submit(modal, "explain").callback(ix)
        ix.response.defer.assert_awaited_with(ephemeral=True, with_message=True)
        assert value(ix) == "private reply"
        assert [m["content"] for m in complete.await_args.args[2]] == [
            second.results[1][1],
            "explain",
        ]
        assert not await bot.storage.db.execute_fetchall("SELECT * FROM turn")
        ix.channel.send.assert_not_awaited()
        bot.get_cog("Knowledge").fallback = True
        await invoke(bot.get_cog("Knowledge"), "recall", ix, "note")
        assert result(ix)[0].colour.value == theme.WARN


@pytest.mark.parametrize(
    "change", ["edited", "permission", "public", "deleted", "unbind", "stopped", "during"]
)
async def test_note_access_rechecked(cfg, change, monkeypatch):
    async with application(cfg) as bot:
        ix = target(5)
        cache = await notes(bot, ix, 1)
        _, view = result(ix)
        await view.children[-1].callback(ix)
        modal = ix.response.send_modal.await_args.args[0]

        async def revoke(*args):
            ix.permissions.read_message_history = False
            return {"text": "secret"}

        complete = AsyncMock(side_effect=revoke)
        monkeypatch.setattr(recall_views, "complete", complete)
        cog = bot.get_cog("Knowledge")
        if change == "edited":
            cache[1].content = "changed"
        elif change == "permission":
            ix.permissions.read_message_history = False
        elif change == "public":
            ix.channel.permissions_for.side_effect = None
        elif change == "deleted":
            await cog.delete([1])
        elif change == "unbind":
            await invoke(cog, "unbind", ix)
            await invoke(cog, "bind", ix)
        elif change == "stopped":
            view.stop()
        await submit(modal, "question").callback(ix)
        assert complete.await_count == int(change == "during")
        if change == "edited":
            assert (await cog.search("changed"))[0][2] == "changed"
        assert value(ix) in (t("denied"), t("stale"))
        ix.channel.send.assert_not_awaited()


async def test_music_components(cfg):
    async with application(replace(cfg, extensions=frozenset())) as bot:
        ix = fake()
        p = setup_player(bot, ix)
        view = MusicView(bot.music, "en-US", p)
        ids(view, "mu")
        assert view.children[0].disabled and view.children[-1].disabled
        assert view.children[1].style == nc.ButtonStyle.primary
        assert str(view.children[1].emoji) == "⏸️"
        assert not view.children[6].label and str(view.children[6].emoji) == "🔀"
        await control(view, "pause")(ix)
        p.volume = 150
        view = MusicView(bot.music, "en-US", p)
        assert (
            view.children[1].style == nc.ButtonStyle.success and str(view.children[1].emoji) == "▶️"
        )
        assert view.children[8].disabled
        await control(view, "queue")(ix)
        args = ix.response.send_message.await_args.kwargs
        assert args["embed"].colour.value == theme.INFO
        assert [b.get("label") for b in args["view"].to_components()[0]["components"]] == [
            None,
            "1/2",
            None,
        ]
        await control(view, "stop")(ix)
        assert ix.response.send_message.await_args.kwargs["embed"].colour.value == theme.WARN
        p.state.clear()
        p.volume = 0
        view = MusicView(bot.music, "en-US", p)
        assert all(view.children[i].disabled for i in (0, 1, 2, 4, 7, 9))


async def test_persistent_ids_restart_and_archive(cfg):
    ix = interaction()
    async with application(cfg) as bot:
        for view in bot.all_views:
            module = {MusicView: "mu", ai.Card: "ai", ai.Reply: "ai", dotmail.Actions: "dm"}[
                type(view)
            ]
            assert view.is_persistent()
            ids(view, module)
        await invoke(bot.get_cog("AI"), "workspace", ix)
        ix.message = ix.channel.cache[10]
        card = ix.message.fields["view"]
        assert all(b.emoji for b in card.children[1:])
        assert card.children[0].options[0].default
        reply = ai.Reply(bot.get_cog("AI"), t, 1, 3)
        assert [b.get("label") for b in reply.to_components()[0]["components"]] == [
            t("retry"),
            None,
            "2/3",
            None,
            t("copy"),
        ]
        assert reply.children[2].disabled
        ids(
            image.Controls(
                bot.get_cog("Image"), ix, image.Request("a", "1:1"), t, "https://example.org"
            ),
            "img",
        )
    async with application(cfg) as bot:
        registered = next(v for v in bot.all_views if isinstance(v, ai.Card))
        ix.data = {"values": ["Gemini"]}
        await registered.children[0].callback(ix)
        assert ix.message.edit.await_args.kwargs["view"].children[0].options[1].default
        await control(registered, "archive")(ix)
        fields = ix.message.edit.await_args.kwargs
        assert fields["view"] is None and fields["embed"].colour.value == theme.IDLE


async def test_dotmail_actions_and_binding(cfg):
    ix = interaction(nc.DMChannel)
    async with application(cfg) as bot:
        cog = bot.get_cog("DotMail")
        await invoke(cog, "dotbind", ix)
        embed, view = result(ix)
        ids(view, "dm")
        assert embed.colour.value == theme.IDLE and view.children[0].style == nc.ButtonStyle.primary
        await view.children[0].callback(ix)
        await invoke(cog, "dotbind", ix)
        embed, view = result(ix)
        assert (
            embed.colour.value == theme.SUCCESS and view.children[0].style == nc.ButtonStyle.danger
        )
        alert = dotmail.Alert(1, "info", "text", 120, None, 0).embed(cfg.mail, t)
        assert alert.colour.value == theme.INFO and alert.fields[1].value == "<t:120:R>"
        await cog.db.execute(
            "INSERT INTO outbox(account,uid,subject,body,stamp,message) VALUES(?,1,'info','text',120,?)",
            (cog.account, ix.message.id),
        )
    async with application(cfg) as bot:
        actions = next(v for v in bot.all_views if isinstance(v, dotmail.Actions))
        assert [b.style for b in actions.children] == [
            nc.ButtonStyle.primary,
            nc.ButtonStyle.success,
            nc.ButtonStyle.secondary,
        ]
        await control(actions, "later")(ix)
        embed, view = result(ix, True)
        assert embed.colour.value == theme.IDLE and view is None


async def test_pre_upgrade_card_still_checks_owner(cfg):
    ix = interaction()
    async with application(cfg) as bot:
        await invoke(bot.get_cog("AI"), "workspace", ix)
        ix.message = ix.channel.cache[10]
    async with application(cfg) as bot:
        ix.type = nc.InteractionType.component
        ix.data = {"custom_id": "eb:Card:model", "values": ["Gemini"]}
        ix.user.id = 7
        await bot.legacy_control(ix)
        ix.response.send_message.assert_awaited_with(t("denied"), ephemeral=True)
        ix.user.id = 3
        await bot.legacy_control(ix)
        ids(ix.message.edit.await_args.kwargs["view"], "ai")
        assert (await bot.get_cog("AI").workspace_for((1, 5))).model == "Gemini"


async def test_recall_without_ai(cfg):
    async with application(replace(cfg, extensions=frozenset({"knowledge"}))) as bot:
        ix = target(5)
        await notes(bot, ix, 1)
        _, view = result(ix)
        assert (
            view.children[0].disabled and view.children[2].disabled and view.children[-1].disabled
        )
        await view.children[-1].callback(ix)
        ix.response.send_modal.assert_not_awaited()
