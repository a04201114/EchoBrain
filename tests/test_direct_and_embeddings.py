"""Acceptance tests for owner-controlled DM routing and local embeddings."""

import asyncio
import sqlite3
from dataclasses import replace
from importlib.resources import files
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import nextcord as nc
import pytest
from test_milestone2 import cfg as cfg
from test_milestone2 import interaction, msg, value
from test_milestone2 import smtp as smtp

from echobrain.bootstrap import application
from echobrain.cogs import ai, knowledge
from echobrain.i18n import tr
from echobrain.settings import Settings


async def panel(bot, ix):
    cog = bot.get_cog("DotMail")
    await cog.dotbind.callback(cog, ix)
    return ix.edit_original_message.await_args.kwargs["view"]


async def choose(bot, ix):
    view = await panel(bot, ix)
    await view.children[0].callback(ix)
    return view


async def dispatch(bot, message):
    await asyncio.gather(
        *(cog.on_message(message) for cog in (bot.get_cog("AI"), bot.get_cog("DotMail")) if cog)
    )


def deliveries(smtp):
    return smtp.return_value.__enter__.return_value.send_message


async def test_confirmation_owner_scope_and_persistence(cfg, smtp, monkeypatch):
    ix = interaction(nc.DMChannel)
    sdk = AsyncMock()
    monkeypatch.setattr(ai, "complete", sdk)
    async with application(cfg) as bot:
        view = await panel(bot, ix)
        assert not view.bound and cfg.mail.target in value(ix)
        assert ix.response.defer.await_args.kwargs["ephemeral"]
        await dispatch(bot, msg(ix, "unconfirmed", 889))
        await view.children[0].callback(interaction(nc.DMChannel, user=4))
        other = interaction(nc.DMChannel)
        other.channel.id = 6
        await view.children[0].callback(other)
        await view.children[0].callback(interaction(nc.TextChannel))
        assert (await bot.storage.direct.get(3))[0] == "off"
        ix.id = 900
        await view.children[0].callback(ix)
        assert ix.response.edit_message.await_args.kwargs["view"] is None
        await dispatch(bot, msg(ix, "before activation", 899))
        await dispatch(bot, msg(other, "unbound channel", 902))
        assert not smtp.called
        message = msg(ix, "only once", 903)
        await asyncio.gather(dispatch(bot, message), dispatch(bot, message))
        assert deliveries(smtp).call_count == 1
        assert deliveries(smtp).call_args.args[0].get_content().strip() == "only once"
        assert deliveries(smtp).call_args.kwargs["to_addrs"] == [cfg.mail.target]
    async with application(cfg) as bot:
        await dispatch(bot, message)
        await dispatch(bot, msg(ix, "still bound", 904))
        assert deliveries(smtp).call_count == 2
        ix.id = 905
        assert (await choose(bot, ix)).bound
        await dispatch(bot, msg(ix, "no forwarding", 906))
        await dispatch(bot, msg(ix, "dot: explicit", 907))
        assert deliveries(smtp).call_count == 3
    async with application(cfg) as bot:
        await dispatch(bot, msg(ix, "still off", 908))
        assert deliveries(smtp).call_count == 3
    sdk.assert_not_awaited()


async def test_switch_ai_to_mail_and_back(cfg, smtp, monkeypatch):
    ix = interaction(nc.DMChannel)
    sdk = AsyncMock(side_effect=TimeoutError)
    monkeypatch.setattr(ai, "complete", sdk)
    async with application(cfg) as bot:
        cog = bot.get_cog("AI")
        stale = await panel(bot, ix)
        await cog.workspace.callback(cog, ix)
        ix.id = 890
        await stale.children[0].callback(ix)
        assert ix.response.edit_message.await_args.kwargs["content"] == tr("en-US", "stale")
        await dispatch(bot, msg(ix, "AI error", 891))
        assert not smtp.called and sdk.await_count == 1
        ix.id = 892
        await choose(bot, ix)
        assert (await cog.workspace_for((0, 3))).archived
        await cog.workspace.callback(cog, ix)
        assert value(ix) == tr("en-US", "unbind_first")
        smtp.side_effect = TimeoutError
        failed = msg(ix, "SMTP error", 893)
        await dispatch(bot, failed)
        await dispatch(bot, failed)
        assert smtp.call_count == 1 and sdk.await_count == 1
        assert ix.channel.send.await_args.args[0] == tr("en-US", "uncertain")
        ix.id = 894
        await choose(bot, ix)
        await dispatch(bot, msg(ix, "not AI", 895))
        assert sdk.await_count == 1
        ix.id = 896
        await cog.workspace.callback(cog, ix)
        await dispatch(bot, failed)
        await dispatch(bot, msg(ix, "AI again", 897))
        assert sdk.await_count == 2 and smtp.call_count == 1


async def test_bound_filters_and_manual_commands(cfg, smtp):
    ix = interaction(nc.DMChannel)
    async with application(cfg) as bot:
        await choose(bot, ix)
        for i, body in enumerate(
            (
                " ",
                " /workspace",
                "/dot other",
                "/dotbind",
                "!help",
                "?ask",
                ".test",
                "／命令",
                "dot:   ",
            ),
            900,
        ):
            await dispatch(bot, msg(ix, body, i))
        for i, change in enumerate(
            (
                {"webhook_id": 4},
                {"author": NS(bot=True, id=3)},
                {"author": NS(bot=False, id=6)},
                {"type": nc.MessageType.pins_add},
                {"channel": Mock(spec=nc.TextChannel, id=5)},
                {"guild": NS(id=1)},
            ),
            920,
        ):
            event = msg(ix, "ignored", i)
            vars(event).update(change)
            await dispatch(bot, event)
        assert not smtp.called
        await dispatch(bot, msg(ix, "DoT: prefixed", 940))
        ix.id = 941
        cog = bot.get_cog("DotMail")
        await cog.dot.callback(cog, ix, "command")
        assert [c.args[0].get_content().strip() for c in deliveries(smtp).call_args_list] == [
            "prefixed",
            "command",
        ]


@pytest.mark.parametrize("change", ["owner", "address", "target", "disabled"])
async def test_revocation_on_config_change(cfg, smtp, change):
    ix = interaction(nc.DMChannel)
    async with application(cfg) as bot:
        await choose(bot, ix)
    if change == "owner":
        new = replace(cfg, owner_id=42)
    elif change == "disabled":
        new = replace(cfg, extensions=frozenset({"ai"}), mail=None)
    else:
        new = replace(cfg, mail=replace(cfg.mail, **{change: "another@example.org"}))
    async with application(new) as bot:
        await dispatch(bot, msg(ix, "no", 900))
        await dispatch(bot, msg(interaction(nc.DMChannel, new.owner_id), "no", 901))
    async with application(cfg) as bot:
        await dispatch(bot, msg(ix, "still off", 902))
    assert not smtp.called


async def test_v2_upgrade_and_no_ai_fallback(cfg, smtp):
    root = files("echobrain.storage").joinpath("migrations")
    with sqlite3.connect(cfg.data / "echobrain.sqlite3") as db:
        for sql in ("001_initial.sql", "002_integrations.sql"):
            db.executescript(root.joinpath(sql).read_text())
        db.execute("INSERT INTO sent VALUES ('old',900)")
        db.execute("INSERT INTO workspace(guild,thread,creator,model) VALUES(0,3,3,'Ollama')")
    ix = interaction(nc.DMChannel)
    async with application(cfg) as bot:
        await dispatch(bot, msg(ix, "unknown old channel", 889))
        await choose(bot, ix)
        await dispatch(bot, msg(ix, "old message", 900))
        assert not smtp.called
        await dispatch(bot, msg(ix, "new message", 901))
        assert smtp.call_count == 1


def make_model(folder):
    # A tiny synthetic word lookup graph. No network, downloads or model weights from others.
    import onnx
    from onnx import TensorProto as T
    from onnx import helper
    from tokenizers import Tokenizer, models, pre_tokenizers

    folder.mkdir()
    tokenizer = Tokenizer(
        models.WordLevel({"unknown": 0, "cat": 1, "kitten": 2, "bus": 3}, unk_token="unknown")
    )
    tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
    tokenizer.save(str(folder / "tokenizer.json"))
    matrix = helper.make_tensor("matrix", T.FLOAT, [4, 2], [0, 1, 1, 0, 1, 0, 0, 1])
    graph = helper.make_graph(
        [helper.make_node("Gather", ["matrix", "input_ids"], ["last_hidden_state"])],
        "lookup",
        [helper.make_tensor_value_info("input_ids", T.INT64, [1, "seq"])],
        [helper.make_tensor_value_info("last_hidden_state", T.FLOAT, [1, "seq", 2])],
        [matrix],
    )
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 13)], ir_version=9)
    onnx.save(model, folder / "model.onnx")


async def test_local_model_and_cache(cfg, monkeypatch):
    folder = cfg.data / "local"
    make_model(folder)
    monkeypatch.setenv("KNOWLEDGE_EMBEDDING_DIR", str(folder))
    assert Settings.from_env().embedding_dir == folder
    async with application(cfg) as bot:
        cog = bot.get_cog("Knowledge")
        await cog.update(1, "kitten")
        await cog.update(2, "bus")
        assert not await cog.search("cat")
    enabled = replace(cfg, embedding_dir=folder)
    async with application(enabled) as bot:
        cog = bot.get_cog("Knowledge")
        assert [r[1] for r in await cog.search("cat")] == [1]
        assert not cog.fallback
        assert await cog.db.execute_fetchall("SELECT count(*) FROM note_embedding") == [(2,)]
    async with application(enabled) as bot:
        cog = bot.get_cog("Knowledge")
        original = knowledge.LocalEncoder.encode
        calls = []

        def traced(self, text):
            calls.append(text)
            return original(self, text)

        monkeypatch.setattr(knowledge.LocalEncoder, "encode", traced)
        assert await cog.search("cat")
        assert calls == ["cat"]
        await cog.update(1, "bus")
        assert not await cog.search("cat")
        assert calls[-1] == "bus"
        await cog.delete([1, 2])
        assert not await cog.db.execute_fetchall("SELECT * FROM note_embedding")


@pytest.mark.parametrize("failure", ["missing", "dependency", "runtime"])
async def test_lexical_fallback(cfg, monkeypatch, failure):
    if failure == "dependency":
        monkeypatch.setattr(knowledge, "LocalEncoder", Mock(side_effect=ImportError))
    if failure == "runtime":
        stub = Mock(fingerprint="v1")
        stub.score.side_effect = RuntimeError
        monkeypatch.setattr(knowledge, "LocalEncoder", Mock(return_value=stub))
    async with application(replace(cfg, embedding_dir=cfg.data / "absent")) as bot:
        cog = bot.get_cog("Knowledge")
        await cog.update(11, "中文資料")
        assert [r[1] for r in await cog.search("中文")] == [11]
        assert cog.fallback
        assert await cog.search("資料")


async def test_failure_to_confirm_disables_forwarding(cfg, smtp):
    ix = interaction(nc.DMChannel)
    async with application(cfg) as bot:
        ix.response.edit_message.side_effect = TimeoutError
        with pytest.raises(TimeoutError):
            await choose(bot, ix)
        assert (await bot.storage.direct.get(3))[0] == "off"
        await dispatch(bot, msg(ix, "not confirmed", 900))
        assert not smtp.called


async def test_owner_and_partial_channel_validation(cfg, smtp):
    async with application(replace(cfg, extensions=frozenset({"dotmail"}))) as bot:
        ix = interaction(nc.DMChannel)
        cog = bot.get_cog("DotMail")
        ix.channel.recipient = NS(id=9)
        await cog.dotbind.callback(cog, ix)
        assert value(ix) == tr("en-US", "denied")
        ix.channel = bot.get_partial_messageable(5, type=nc.ChannelType.private)
        ix.context = nc.InteractionContextType.bot_dm
        await choose(bot, ix)
        dm = interaction(nc.DMChannel)
        dm.channel.recipient = NS(id=9)
        await dispatch(bot, msg(dm, "wrong recipient", 900))
        assert not smtp.called
        dm.channel.recipient = NS(id=3)
        await dispatch(bot, msg(dm, "verified", 901))
        assert deliveries(smtp).call_count == 1
        await choose(bot, ix)
        await dispatch(bot, msg(dm, "off", 902))
        assert deliveries(smtp).call_count == 1


async def test_recall_permission_before_loading_model(cfg, monkeypatch):
    stub = Mock(side_effect=ImportError)
    monkeypatch.setattr(knowledge, "LocalEncoder", stub)
    async with application(replace(cfg, embedding_dir=cfg.data / "missing")) as bot:
        cog = bot.get_cog("Knowledge")
        ix = interaction(nc.TextChannel)
        ix.guild.default_role = object()
        await cog.recall.callback(cog, ix, "private")
        assert value(ix) == tr("en-US", "denied")
        stub.assert_not_called()
        ix.channel.permissions_for.side_effect = lambda user: NS(
            view_channel=user is ix.user, read_message_history=True
        )
        await cog.recall.callback(cog, ix, "private")
        assert tr("en-US", "embedding_fallback") in value(ix)
        stub.assert_called_once()
