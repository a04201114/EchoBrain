import json
import sqlite3
import ssl
from email.message import EmailMessage
from importlib.resources import files
from io import BytesIO
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock, Mock

import nextcord as nc
import pytest
from PIL import Image
from test_discord import control, fake, setup_player

from echobrain import mail, models
from echobrain.bootstrap import application
from echobrain.cogs import ai, dev_bridge, image
from echobrain.cogs.dotmail import COLORS, Actions
from echobrain.i18n import TEXT, tr
from echobrain.settings import FUTURE, PROVIDERS, MailSettings, Settings
from echobrain.ui import mood
from echobrain.ui.music_views import MusicView


@pytest.fixture
def cfg(tmp_path):
    return Settings(
        tmp_path,
        default="en-US",
        owner_id=3,
        extensions=frozenset(FUTURE),
        models={"Ollama": "ollama_chat/local", "Gemini": "gemini/test"},
        gemini_key="example",
        inbox_guild=1,
        inbox_channel=5,
        # Exercise the original manual binding workflow in this suite.
        mail=MailSettings("test@example.org", "example", "target@example.org", auto_bind=False),
        workspace=tmp_path,
    )


@pytest.fixture
async def app(cfg):
    async with application(cfg) as b:
        yield b


def interaction(kind=nc.Thread, user=3):
    ix = fake(user=user)
    ix.id = 888
    ix.user.bot = False
    ix.response.send_modal = AsyncMock()
    ch = ix.channel = Mock(spec=kind, id=5, owner_id=3, archived=False, guild=ix.guild)
    if kind == nc.DMChannel:
        ix.guild_id = ix.guild = None
        ch.recipient = None
    else:
        ch.permissions_for.return_value = NS(
            view_channel=True,
            send_messages_in_threads=True,
            read_message_history=True,
            manage_threads=False,
        )
    messages = ch.cache = {}

    async def send(*args, **kwargs):
        mid = len(messages) + 10
        messages[mid] = NS(
            id=mid, pin=AsyncMock(), delete=AsyncMock(), edit=AsyncMock(), fields=kwargs
        )
        return messages[mid]

    ch.send = AsyncMock(side_effect=send)
    ch.get_partial_message = messages.__getitem__
    return ix


def msg(ix, body, mid=81):
    return NS(
        id=mid,
        author=ix.user,
        channel=ix.channel,
        content=body,
        webhook_id=None,
        jump_url="https://discord.com/channels/1/5/" + str(mid),
    )


def submit(modal, *values):
    for item, value in zip(modal.children, values, strict=True):
        item.refresh_state({"value": value}, None, None)
    return modal


def value(ix):
    args = ix.edit_original_message.await_args.kwargs
    return args["content"] if args.get("content") is not None else args["embed"].description


async def test_migration_and_all_commands(cfg):
    with sqlite3.connect(cfg.data / "echobrain.sqlite3") as db:
        db.executescript(
            files("echobrain.storage").joinpath("migrations", "001_initial.sql").read_text()
        )
        db.execute("INSERT INTO languages VALUES('user',7,'ja')")
    async with application(cfg) as bot:
        assert (await bot.storage.db.execute_fetchall("PRAGMA user_version")) == [(6,)]
        assert await bot.storage.languages.get(None, 7) == "ja"
        assert bot.intents.message_content and bot.intents.dm_messages

        def check(spec):
            for k in ("name_localizations", "description_localizations"):
                assert set(spec[k]) == set(TEXT)
            for child in spec.get("options", []):
                check(child)

        commands = {c.name: c.get_payload(None) for c in bot.get_all_application_commands()}
        assert {"workspace", "dot", "image", "dev", "recall"} <= commands.keys()
        for spec in commands.values():
            check(spec)
        assert {s["name"] for s in commands["image"]["options"]} == {"generate", "edit"}
        assert set(commands["dev"]["contexts"]) == {0, 1}
        assert commands["dot"]["contexts"] == [1]
        assert all(v.is_persistent() for v in bot.all_views)


async def test_disabled(tmp_path):
    async with application(Settings(tmp_path)) as bot:
        assert not bot.intents.message_content and not bot.intents.dm_messages
        assert set(bot.cogs) == {"Music", "Lang"}


def test_models_from_env(monkeypatch):
    for key in ("OPENAI", "ANTHROPIC", "DEEPSEEK", "GEMINI"):
        monkeypatch.setenv(key + "_API_KEY", "example")
    monkeypatch.setenv("ENABLE_AI", "true")
    monkeypatch.setenv("AI_MODEL", "Gemini")
    assert set(Settings.from_env().models) == set(PROVIDERS)
    monkeypatch.setenv("DOTMAIL_ENABLED", "true")
    with pytest.raises(ValueError):
        Settings.from_env()


def test_pages():
    suffix = "\n-# metadata"
    s = "short\n\n" + "🚀" * 3100 + "\n上一段\n\nlast"
    chunks = models.pages(s, suffix)
    assert chunks[0] == "short\n\n" + suffix
    assert all(models.units(c) <= 2000 for c in chunks)
    assert "".join(c.removesuffix(suffix) for c in chunks) == s


async def test_litellm_stream(cfg, monkeypatch):
    async def stream():
        for word in ("a", "b", "c"):
            yield NS(choices=[NS(delta=NS(content=word))])
        yield NS(choices=[], usage=NS(total_tokens=17))

    sdk = Mock(acompletion=AsyncMock(return_value=stream()))
    monkeypatch.setattr(models, "library", lambda: sdk)
    monkeypatch.setattr(models, "monotonic", Mock(side_effect=[0, 0.2, 1.5, 1.6, 1.8, 2, 2.1]))
    preview = AsyncMock()
    result = await models.complete(cfg, "Ollama", [], preview)
    preview.assert_awaited_once_with("ab")
    assert result["tokens"] == 17 and result["text"] == "abc"
    kwargs = sdk.acompletion.await_args.kwargs
    assert (
        kwargs["api_base"] == cfg.ollama_url
        and kwargs["model"] == "ollama_chat/local"
        and kwargs["stream"]
    )


async def test_ai_workspace_controls_and_restart(cfg, monkeypatch):
    complete = AsyncMock(
        side_effect=[
            dict(text=x, model="Gemini", tokens=4, seconds=1)
            for x in ("hello", "second", "third", "again")
        ]
    )
    monkeypatch.setattr(ai, "complete", complete)
    ix = interaction()
    ch = ix.channel
    async with application(cfg) as b:
        cog = b.get_cog("AI")
        await cog.workspace.callback(cog, ix)
        assert value(ix) == "Done."
        card = ix.message = ch.cache[10]
        card.pin.assert_awaited_once()
        controls = card.fields["view"].children
        ix.data = {"values": ["Gemini"]}
        await controls[0].callback(ix)
        await controls[1].callback(ix)
        await submit(ix.response.send_modal.await_args.args[0], "friendly").callback(ix)
        ws = await cog.workspace_for((1, 5))
        assert ws.model == "Gemini" and ws.persona == "friendly"
        assert not await cog.workspace_for((2, 5))
        await cog.on_message(msg(ix, "question"))
        assert complete.await_args.args[2][0]["content"] == "friendly"
        first = ix.message = ch.cache[11]
        view = first.edit.await_args.kwargs["view"]
        assert "4 tokens" in first.edit.await_args.kwargs["content"]
        await view.children[0].callback(ix)
        await view.children[1].callback(ix)
        assert (await cog.history((1, 5)))[0].reply["text"] == "hello"
        await control(view, "next")(ix)
        ix.data = {"values": ["Ollama"]}
        await control(view, "other")(ix)
        assert complete.await_args.args[1] == "Ollama"
        await control(view, "copy")(ix)
        assert ix.edit_original_message.await_args.kwargs["file"].filename.endswith(".md")
        await cog.on_message(msg(ix, "follow up"))
        assert complete.await_args.args[2][-2]["content"] == "third"
        first.edit.assert_awaited_with(view=None)
        await view.children[0].callback(ix)
        ix.response.send_message.assert_awaited_with(tr("en-US", "stale"), ephemeral=True)
    async with application(cfg) as b:
        cog = b.get_cog("AI")
        assert len(await cog.history((1, 5))) == 2
        assert not await cog.history((1, 6))
        ix.message = card
        ix.user.id = 4
        await cog.action("clear", ix)
        assert await cog.history((1, 5))
        ix.user.id = 3
        await cog.action("clear", ix)
        assert not await cog.history((1, 5))
        await cog.action("archive", ix)
        ch.edit.assert_awaited_once_with(archived=True)
        assert (await cog.workspace_for((1, 5))).archived


async def test_ai_failures_and_dm_routing(app, monkeypatch):
    cog = app.get_cog("AI")
    ix = interaction(nc.DMChannel)
    await cog.workspace.callback(cog, ix)
    assert (await cog.workspace_for((0, 3))).creator == 3
    complete = AsyncMock(side_effect=TimeoutError)
    monkeypatch.setattr(ai, "complete", complete)
    await cog.on_message(msg(ix, "  DoT: mail"))
    complete.assert_not_awaited()
    await cog.on_message(msg(ix, "chat", ix.id + 1))
    assert ix.channel.send.await_args.args[0] == tr("en-US", "failed")
    assert not await cog.history((0, 3))
    ix.user.id = 8
    await cog.on_message(msg(ix, "private"))
    assert complete.await_count == 1
    other = interaction(user=9)
    await cog.workspace.callback(cog, other)
    assert value(other) == tr("en-US", "workspace_only")


@pytest.mark.parametrize("choice", ["all", "select", "deny"])
async def test_mood(app, monkeypatch, choice):
    ix = fake()
    ix.response.send_modal = AsyncMock()
    p = setup_player(app, ix)
    monkeypatch.setattr(mood, "complete", AsyncMock(return_value={"text": '["a","b"]'}))
    lookup = AsyncMock(side_effect=[[NS(video_id=c * 11, title=c)] for c in "ab"])
    monkeypatch.setattr(mood, "search_youtube", lookup)
    await control(MusicView(app.music), "ai")(ix)
    form = ix.response.send_modal.await_args.args[0]
    await submit(form, "calm", "2").callback(ix)
    view = ix.edit_original_message.await_args.kwargs["view"]
    assert view.children[1].custom_id == f"eb:mu:add_all:{view.id}"
    assert view.children[1].style == nc.ButtonStyle.primary
    assert lookup.await_count == 2
    ix.data = {"values": ["a" * 11]}
    if choice == "deny":
        ix.user.id = 999
    await view.children[int(choice == "all")].callback(ix)
    assert len(p.state.waiting) == 8 + {"all": 2, "select": 1, "deny": 0}[choice]


def png():
    buf = BytesIO()
    Image.new("RGB", (3, 2)).save(buf, "PNG")
    return buf.getvalue()


async def test_google_sdk_and_views(app, monkeypatch):
    from google import genai
    from google.genai import types

    data = png()
    result = types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                content=types.Content(
                    parts=[
                        types.Part.from_bytes(data=data, mime_type="image/png") for _ in range(4)
                    ]
                )
            )
        ]
    )
    api = Mock(
        aio=NS(models=NS(generate_content=AsyncMock(return_value=result)), aclose=AsyncMock())
    )
    monkeypatch.setattr(genai, "Client", Mock(return_value=api))
    ix = interaction()
    ix.original_message = AsyncMock(return_value=NS(jump_url="https://discord.com/channels/1/5/11"))
    ix.edit_original_message.return_value = NS(
        attachments=[NS(url="https://example.org/image.png")]
    )
    attachment = NS(size=len(data), content_type="image/png", read=AsyncMock(return_value=data))
    cog = app.get_cog("Image")
    await cog.edit.callback(cog, ix, "blue", attachment, "1:1")
    call = api.aio.models.generate_content.await_args.kwargs
    assert call["contents"][1].inline_data.data == data
    assert call["model"] == app.settings.image_model
    first, last = ix.edit_original_message.await_args_list
    assert len(first.kwargs["files"]) == 4 and all(f.fp.closed for f in first.kwargs["files"])
    assert {e.url for e in first.kwargs["embeds"]} == {ix.original_message.return_value.jump_url}
    assert len(first.kwargs["embeds"][0].fields) == 3
    controls = last.kwargs["view"].children
    await controls[0].callback(ix)
    assert ix.edit_original_message.await_args_list[-2].kwargs["embeds"][0].fields[2].value == "2"
    await controls[1].callback(ix)
    await submit(ix.response.send_modal.await_args.args[0], "red").callback(ix)
    assert api.aio.models.generate_content.await_args.kwargs["contents"][0] == "red"
    ix.data = {"values": ["16:9"]}
    await controls[3].callback(ix)
    assert (
        api.aio.models.generate_content.await_args.kwargs["config"].image_config.aspect_ratio
        == "16:9"
    )
    ix.user.id = 9
    await controls[0].callback(ix)
    ix.response.send_message.assert_awaited_with(tr("en-US", "denied"), ephemeral=True)
    assert api.aio.aclose.await_count == api.close.call_count == 4


@pytest.mark.parametrize("mime,size", [("image/jpeg", 3), ("image/png", 10**8), ("text/html", 3)])
async def test_reject_bad_image(app, mime, size):
    ix = interaction()
    ix.original_message = AsyncMock()
    attachment = NS(content_type=mime, size=size, read=AsyncMock(return_value=b"bad"))
    cog = app.get_cog("Image")
    await cog.run(ix, image.Request("prompt", "1:1", attachment))
    assert ix.edit_original_message.await_args.kwargs["view"] is None
    if size > 3 or mime == "text/html":
        attachment.read.assert_not_awaited()


async def test_image_error(app, monkeypatch):
    ix = interaction()
    ix.original_message = AsyncMock()
    monkeypatch.setattr(image, "generate", AsyncMock(side_effect=TimeoutError))
    cog = app.get_cog("Image")
    await cog.create.callback(cog, ix, "trees", "4:3")
    assert ix.edit_original_message.await_args.kwargs["embed"].description == tr("en-US", "failed")


async def test_private_index_and_sync(app, monkeypatch):
    cog = app.get_cog("Knowledge")
    ix = interaction(nc.TextChannel)
    ix.guild.default_role = object()
    perms = ix.channel.permissions_for.return_value
    ix.channel.permissions_for.side_effect = lambda actor: (
        NS(view_channel=False) if actor is ix.guild.default_role else perms
    )
    note = msg(ix, "中文資料 hello world")
    await cog.on_message(note)
    await cog.on_message(note)
    assert len(await cog.search("中文")) == 1
    assert (await cog.search("worl"))[0][1] == note.id
    monkeypatch.setattr(app, "get_channel", lambda _: ix.channel)
    ix.channel.fetch_message = AsyncMock(return_value=note)
    await cog.recall.callback(cog, ix, "hello")
    ix.response.defer.assert_awaited_with(ephemeral=True)
    assert ix.edit_original_message.await_args.kwargs["view"].children[3].url == note.jump_url
    note.content = "revision"
    assert "hello" not in (await recall_text(cog, ix, "hello"))
    event = NS(guild_id=1, channel_id=5, message_id=note.id, data={"content": note.content})
    await cog.on_raw_message_edit(event)
    assert await cog.search("revision") and not await cog.search("hello")
    perms.read_message_history = False
    assert await recall_text(cog, ix, "revision") == tr("en-US", "denied")
    perms.read_message_history = True
    ix.guild_id = 2
    assert await recall_text(cog, ix, "revision") == tr("en-US", "denied")
    ix.guild_id = 1
    ix.channel.id = 7
    assert await recall_text(cog, ix, "revision") == tr("en-US", "denied")
    ix.channel.id = 5
    ix.channel.permissions_for.side_effect = None
    assert await recall_text(cog, ix, "revision") == tr("en-US", "denied")
    await cog.on_raw_message_delete(event)
    assert not await cog.search("revision")
    await cog.update(123, "private")
    event.message_ids = {123}
    await cog.on_raw_bulk_message_delete(event)
    assert not await cog.search("private")


async def recall_text(cog, ix, q):
    await cog.recall.callback(cog, ix, q)
    return value(ix)


async def test_dev_allowlist_and_audit(app, monkeypatch):
    cfg = app.settings
    proc = AsyncMock(
        return_value=json.dumps(
            {
                "ok": True,
                "result": {
                    "worktree": {
                        "path": str(cfg.workspace),
                        "workspaceStatus": "in-review",
                        "comment": "sensitive",
                        "childWorktreeIds": ["sensitive"],
                    }
                },
            }
        ).encode()
    )
    monkeypatch.setattr(dev_bridge, "subprocess_output", proc)
    monkeypatch.setenv("ORCA_CLI_COMMAND", str(cfg.workspace / "orca.exe"))
    cog = app.get_cog("DevBridge")
    ix = interaction(nc.DMChannel)
    await cog.dev.callback(cog, ix)
    assert "In review" in value(ix) and "sensitive" not in value(ix)
    assert proc.await_args.args[1:] == (
        "worktree",
        "show",
        "--environment",
        "local",
        "--worktree",
        "path:" + str(cfg.workspace),
        "--json",
    )
    assert proc.await_args.kwargs == dict(timeout=5, limit=65536)
    proc.side_effect = TimeoutError("sensitive")
    await cog.dev.callback(cog, ix)
    assert value(ix) == tr("en-US", "failed")
    ix.user.id = 7
    await cog.dev.callback(cog, ix)
    assert value(ix) == tr("en-US", "denied")
    assert await app.storage.db.execute_fetchall("SELECT status FROM audit ORDER BY rowid") == [
        ("ok",),
        ("failed",),
        ("denied",),
    ]
    assert proc.await_count == 2


def email_raw(sender="target@example.org", subject="[Dot] Urgent", html=False):
    letter = EmailMessage()
    letter["From"] = sender
    letter["Subject"] = subject
    letter["Message-ID"] = "<abc@example.org>"
    letter["Reply-To"] = "other@example.org"
    if html:
        letter.set_content(
            "<p>hello</p><script>bad</script><blockquote>old</blockquote>", subtype="html"
        )
    else:
        letter.set_content("hello\nOn Monday wrote:\n> old")
    return letter.as_bytes()


def test_mail_parse_filters(cfg):
    assert not mail.parse(email_raw(sender="other@example.org"), cfg.mail)
    assert not mail.parse(email_raw(subject="unrelated"), cfg.mail)
    for html in (True, False):
        assert mail.parse(email_raw(html=html), cfg.mail)[2] == "hello"


@pytest.fixture
def smtp(monkeypatch):
    fake = MagicMock()
    monkeypatch.setattr(mail.smtplib, "SMTP_SSL", fake)
    return fake


async def test_smtp_owner_and_dedup(app, smtp):
    cog = app.get_cog("DotMail")
    ix = interaction(nc.DMChannel)
    await cog.dot.callback(cog, ix, "body")
    assert value(ix) == tr("en-US", "sent")
    assert smtp.call_args.kwargs["context"].verify_mode == ssl.CERT_REQUIRED
    await cog.dot.callback(cog, ix, "body")
    assert value(ix) == tr("en-US", "duplicate")
    await cog.on_message(msg(ix, "AI message"))
    await cog.on_message(msg(ix, "dot: send"))
    ix.user.id = 5
    await cog.dot.callback(cog, ix, "other")
    assert value(ix) == tr("en-US", "denied")
    await cog.on_message(msg(ix, "dot: denied", 71))
    guild = interaction()
    await cog.dot.callback(cog, guild, "denied")
    assert value(guild) == tr("en-US", "denied")
    assert smtp.call_count == 2
    smtp.side_effect = TimeoutError
    assert await cog.transmit(82, "body") == "uncertain"
    assert await cog.transmit(82, "body") == "duplicate"
    assert smtp.call_count == 3


async def test_alert_restart_reply_snooze_done(cfg, monkeypatch, smtp):
    imap = MagicMock()
    monkeypatch.setattr(mail.imaplib, "IMAP4_SSL", imap)
    box = imap.return_value
    box.select.return_value = ("OK", [b"2"])
    box.response.return_value = ("UIDVALIDITY", [b"4"])
    box.uid.side_effect = lambda op, *args: (
        "OK",
        [b"1 2"] if op == "SEARCH" else [(b"", email_raw())],
    )
    owner = NS(send=AsyncMock(return_value=NS(id=99)))
    ix = interaction(nc.DMChannel)
    ix.message.id = 99
    async with application(cfg) as b:
        cog = b.get_cog("DotMail")
        monkeypatch.setattr(b, "get_user", lambda uid: owner if uid == 3 else None)
        await cog.poll()
        await cog.poll()
        assert imap.call_args.kwargs["ssl_context"].check_hostname
        assert await cog.db.execute_fetchall("SELECT count(*) FROM outbox") == [(1,)]
        await cog.deliver()
        await cog.deliver()
        owner.send.assert_awaited_once()
        args = owner.send.await_args.kwargs
        assert args["content"].startswith("hello\n-# <t:")
        assert "embed" not in args
        # Already-posted alert cards still route to the persistent controls.
        buttons = next(v.children for v in b.all_views if isinstance(v, Actions))
        await buttons[0].callback(ix)
        await submit(ix.response.send_modal.await_args.args[0], "reply").callback(ix)
        sent = smtp.return_value.__enter__.return_value.send_message.call_args
        assert sent.kwargs["to_addrs"] == [cfg.mail.target]
        assert sent.args[0]["In-Reply-To"] == "<abc@example.org>"
        await buttons[2].callback(ix)
        await cog.deliver()
        owner.send.assert_awaited_once()
        await cog.db.execute("UPDATE outbox SET due=1")
    async with application(cfg) as b:
        monkeypatch.setattr(b, "get_user", lambda _: owner)
        cog = b.get_cog("DotMail")
        await cog.deliver()
        assert owner.send.await_count == 2
        await cog.action("done", ix)
        assert ix.response.edit_message.await_args.kwargs["embed"].colour.value == COLORS["done"]
        assert await cog.db.execute_fetchall("SELECT done,due FROM outbox") == [(1, None)]
        await cog.on_ready()
        await cog.on_ready()
        assert len(cog.tasks) == 2
        tasks = list(cog.tasks)
    assert all(t.done() for t in tasks)


async def test_real_partial_dm_context(app, smtp):
    ix = interaction(nc.DMChannel)
    ix.channel = app.get_partial_messageable(42, type=nc.ChannelType.private)
    ix.context = nc.InteractionContextType.private_channel
    cog = app.get_cog("DotMail")
    await cog.dot.callback(cog, ix, "body")
    assert value(ix) == tr("en-US", "denied")
    ix.context = nc.InteractionContextType.bot_dm
    await cog.dot.callback(cog, ix, "body")
    assert value(ix) == tr("en-US", "sent")
    assert app.get_cog("AI").interaction_key(ix) == (0, 3)


async def test_installed_litellm_mock_stream(cfg, monkeypatch):
    # Let LiteLLM itself build and decode the stream, with its offline test provider.
    import asyncio

    import tiktoken

    codec = tiktoken.Encoding(
        "offline",
        pat_str=r".",
        mergeable_ranks={bytes([i]): i for i in range(256)},
        special_tokens={},
    )
    monkeypatch.setattr(tiktoken, "get_encoding", lambda name: codec)
    monkeypatch.setattr(tiktoken, "encoding_for_model", lambda model: codec)
    sdk = await asyncio.to_thread(models.library)
    native = sdk.acompletion

    async def synthetic(**kwargs):
        return await native(**kwargs, mock_response="offline response")

    monkeypatch.setattr(sdk, "acompletion", synthetic)
    result = await models.complete(cfg, "Gemini", [{"role": "user", "content": "offline test"}])
    assert result["text"] == "offline response"


async def test_shutdown_cancels_active_stream(cfg, monkeypatch):
    import asyncio

    started = asyncio.Event()

    async def blocked(*args):
        started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(ai, "complete", blocked)
    async with application(cfg) as bot:
        cog = bot.get_cog("AI")
        ix = interaction()
        await cog.workspace.callback(cog, ix)
        task = asyncio.create_task(cog.on_message(msg(ix, "prompt")))
        await asyncio.wait_for(started.wait(), 2)
    assert task.cancelled() and not bot.inflight
    ix.channel.cache[11].delete.assert_awaited_once()


async def test_delivery_retries_account_and_uid(app, monkeypatch):
    cog = app.get_cog("DotMail")
    rows = [("4:5", None, "[Dot] Info", "body", 123)] * 2
    monkeypatch.setattr(mail.Inbox, "receive", Mock(return_value=(rows, {"4": 5}, False)))
    await cog.poll()
    owner = NS(send=AsyncMock(side_effect=TimeoutError))
    monkeypatch.setattr(app, "get_user", lambda _: owner)
    for _ in range(4):
        await cog.db.execute("UPDATE outbox SET due=1")
        await cog.deliver()
    assert owner.send.await_count == 3
    assert owner.send.await_args.kwargs["content"] == "body\n-# <t:123:f>"
    assert await cog.db.execute_fetchall("SELECT attempts FROM outbox") == [(3,)]


async def test_mood_rechecks_voice(app, monkeypatch):
    ix = fake()
    p = setup_player(app, ix)
    from echobrain.i18n import personal

    preview = mood.Mood(app.music, ix, p, await personal(app, ix))

    async def moved(*args):
        ix.user.voice = None
        return {"text": '["invalid"]'}

    monkeypatch.setattr(mood, "complete", moved)
    lookup = AsyncMock()
    monkeypatch.setattr(mood, "search_youtube", lookup)
    await preview.preview(ix, "quiet", "1")
    lookup.assert_not_awaited()
    assert value(ix) == tr("en-US", "join")


def test_environment_switches(monkeypatch, tmp_path):
    for k, v in {
        "OWNER_DISCORD_ID": "3",
        "DEV_BRIDGE_ENABLED": "true",
        "DEV_WORKSPACE": str(tmp_path),
        "DOTMAIL_ENABLED": "true",
        "GPT_EMAIL": "test@example.org",
        "GPT_APP_PASSWORD": "example",
        "DOT_TARGET_EMAIL": "target@example.org",
        "ENABLE_AI": "true",
        "AI_MODEL": "Ollama",
        "ENABLE_IMAGE": "true",
        "GEMINI_API_KEY": "example",
        "ENABLE_KNOWLEDGE": "true",
        "INBOX_GUILD_ID": "1",
        "INBOX_CHANNEL_ID": "5",
    }.items():
        monkeypatch.setenv(k, v)
    cfg = Settings.from_env()
    assert cfg.extensions == frozenset(FUTURE)
    assert "example" not in repr(cfg)
    monkeypatch.setenv("DOT_TARGET_EMAIL", "other@example.org,second@example.org")
    with pytest.raises(ValueError):
        Settings.from_env()
    monkeypatch.setenv("DOTMAIL_ENABLED", "false")
    monkeypatch.setenv("ENABLE_DOTMAIL", "true")
    assert "dotmail" not in Settings.from_env().extensions
