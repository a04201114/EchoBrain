"""Opt-in AI threads. Guild zero is reserved for the owner's DM workspace."""

import asyncio
import json
from collections import defaultdict
from contextlib import suppress
from dataclasses import dataclass
from functools import partial
from io import BytesIO

import nextcord as nc
from nextcord.ext import commands

from ..i18n import localized, option, personal, slash, tr
from ..lifecycle import managed
from ..models import complete, pages
from ..storage.bindings import Binding
from ..storage.direct import direct_text
from ..ui.forms import Form, button, direct, is_owner, select
from ..ui.theme import BRAND, IDLE, display
from .bindings import binding_command, manager, owner


@dataclass
class Workspace:
    creator: int
    model: str
    persona: str
    card: int | None
    archived: bool
    shared: bool = False

    def embed(self, t):
        return nc.Embed(
            title=t("workspace_title") + " · " + self.model,
            colour=IDLE if self.archived else BRAND,
            description=t("role") + " · " + (display(self.persona, 500) or t("standard")),
        )


@dataclass
class Turn:
    id: int | None
    prompt: str
    versions: list
    current: int
    messages: list

    @property
    def reply(self):
        return self.versions[self.current]


class Card(nc.ui.View):
    def __init__(self, cog, t, current=None):
        super().__init__(timeout=None, prevent_update=False)
        select(
            self,
            "model",
            t("model"),
            cog.bot.settings.models,
            cog.action,
            row=0,
            module="ai",
            current=current or cog.bot.settings.model,
        )
        for key, emoji in zip(("role", "export", "clear", "archive"), ("🎭", "📤", "🧹", "📦")):
            button(
                self,
                key,
                t(key),
                cog.action,
                row=1,
                module="ai",
                emoji=emoji,
                style=nc.ButtonStyle.danger if key == "clear" else nc.ButtonStyle.secondary,
            )


class Reply(nc.ui.View):
    def __init__(self, cog, t, version=0, count=1):
        super().__init__(timeout=None, prevent_update=False)
        button(self, "retry", t("retry"), cog.action, module="ai", emoji="🔄")
        button(self, "back", None, cog.action, module="ai", emoji="◀", disabled=version == 0)
        button(self, "version", f"{version + 1}/{count}", cog.action, module="ai", disabled=True)
        button(
            self, "next", None, cog.action, module="ai", emoji="▶", disabled=version == count - 1
        )
        button(self, "copy", t("copy"), cog.action, module="ai", emoji="📋")
        select(self, "other", t("other"), cog.bot.settings.models, cog.action, module="ai")


class AI(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.db = bot.storage.db
        self.locks = defaultdict(asyncio.Lock)
        self.bindings = bot.storage.bindings
        self.direct = bot.storage.direct
        self.locks[0, bot.settings.owner_id] = self.direct.lock
        t = partial(tr, bot.settings.default)
        bot.add_view(Card(self, t))
        bot.add_view(Reply(self, t))

    def key(self, channel, author):
        if isinstance(channel, nc.DMChannel) and author.id == self.bot.settings.owner_id:
            return (0, author.id)
        if isinstance(channel, nc.TextChannel):
            if not self.bindings.get(channel.guild.id, "ai", channel.id):
                return None
            perms = channel.permissions_for(author)
            if perms.view_channel and perms.send_messages and perms.read_message_history:
                return (channel.guild.id, channel.id)
        if isinstance(channel, nc.Thread) and not channel.archived:
            try:
                perms = channel.permissions_for(author)
            except nc.ClientException:
                return None
            if perms.view_channel and perms.send_messages_in_threads and perms.read_message_history:
                return (channel.guild.id, channel.id)
        return None

    @slash("ai_command", name="ai")
    async def ai(self, ix: nc.Interaction):
        pass

    @ai.subcommand(**localized("bind"))
    async def bind(
        self,
        ix: nc.Interaction,
        model: str = nc.SlashOption(**localized("ai_model", "model"), required=False, default=None),
        persona: str = option("persona", required=False, default=None, max_length=1000),
        auto_chat: bool = option("auto_chat", required=False, default=None),
    ):
        await self.configure(ix, "bind", model, persona, auto_chat)

    @ai.subcommand(**localized("unbind"))
    async def unbind(self, ix: nc.Interaction):
        await self.configure(ix, "unbind")

    @ai.subcommand(**localized("status"))
    async def status(self, ix: nc.Interaction):
        await self.configure(ix, "status")

    def can_configure(self, ix):
        resolved = getattr(ix, "permissions", None)
        if resolved and not (resolved.view_channel and resolved.read_message_history):
            return False
        if isinstance(ix.channel, nc.Thread):
            return self.interaction_key(ix) == (ix.guild_id, ix.channel.id)
        perms = ix.channel.permissions_for(ix.user)
        return perms.view_channel and perms.send_messages and perms.read_message_history

    @binding_command("ai")
    async def configure(self, ix, t, action, model=None, persona=None, auto_chat=None):
        key = ix.guild_id, ix.channel.id
        async with self.locks[key]:
            route = self.bindings.get(key[0], "ai", key[1])
            if action == "unbind":
                await self.bindings.set(key[0], "ai", None, key[1])
                return t("ai_unbound")
            if action == "bind":
                if not self.can_configure(ix):
                    return t("denied")
                if isinstance(ix.channel, nc.Thread):
                    existing = await self.workspace_for(key)
                    if existing and not existing.archived and not existing.shared:
                        return t("personal_active")
                if model is None:
                    model = route.model if route else self.bot.settings.model
                if model not in self.bot.settings.models:
                    return t("model_invalid", models=", ".join(self.bot.settings.models))
                if persona is None:
                    persona = route.persona if route else ""
                if auto_chat is None:
                    auto_chat = bool(route.auto_chat) if route else False
                if len(persona) > 1000 or type(auto_chat) is not bool:
                    return t("invalid")
                route = Binding(key[1], model=model, persona=persona.strip(), auto_chat=auto_chat)
                if not await self.bindings.set(key[0], "ai", route, key[1]):
                    return t("binding_conflict")
            if not route:
                return t("ai_unbound")
            return t(
                "ai_bound",
                model=route.model,
                persona=display(route.persona, 500) or t("standard"),
                auto=t("on" if route.auto_chat else "off"),
            )

    async def workspace_for(self, key):
        route = self.bindings.get(key[0], "ai", key[1])
        if route:
            return Workspace(0, route.model, route.persona, None, not route.auto_chat, shared=True)
        rows = await self.db.execute_fetchall(
            "SELECT creator,model,persona,card,archived FROM workspace WHERE guild=? AND thread=?",
            key,
        )
        return Workspace(*rows[0]) if rows else None

    def interaction_key(self, ix):
        if ix.guild_id is None:
            return (0, ix.user.id) if is_owner(self.bot, ix) else None
        key = self.key(ix.channel, ix.user)
        return key if key and key[0] == ix.guild_id else None

    async def save(self, key, ws):
        if ws.shared:
            raise ValueError("Shared settings belong to bindings")
        await self.db.execute(
            "INSERT OR REPLACE INTO workspace VALUES(?,?,?,?,?,?,?)",
            (*key, ws.creator, ws.model, ws.persona, ws.card, ws.archived),
        )

    async def history(self, key, limit=20):
        shared = self.bindings.get(key[0], "ai", key[1]) is not None
        rows = await self.db.execute_fetchall(
            """SELECT id,prompt,versions,current,messages FROM turn
            WHERE guild=? AND thread=? AND shared=? ORDER BY id DESC LIMIT ?""",
            (*key, shared, limit),
        )
        return [Turn(i, p, json.loads(v), c, json.loads(m)) for i, p, v, c, m in reversed(rows)]

    @direct("workspace", guild=True)
    @managed
    async def workspace(self, ix: nc.Interaction):
        await ix.response.defer(ephemeral=True)
        t = await personal(self.bot, ix)
        key = self.interaction_key(ix)
        if (
            not key
            or (key[0] and not isinstance(ix.channel, nc.Thread))
            or (
                key[0]
                and ix.channel.owner_id != ix.user.id
                and not ix.channel.permissions_for(ix.user).manage_threads
            )
        ):
            return await ix.edit_original_message(content=t("workspace_only"))
        async with self.locks[key]:
            try:
                if self.bindings.get(key[0], "ai", key[1]):
                    return await ix.edit_original_message(content=t("shared_active"))
                if not key[0] and (await self.direct.get(ix.user.id))[0] == "mail":
                    return await ix.edit_original_message(content=t("unbind_first"))
                ws = await self.workspace_for(key) or Workspace(
                    ix.user.id, self.bot.settings.model, "", None, False
                )
                if ws.model not in self.bot.settings.models:
                    ws.model = self.bot.settings.model
                old = ws.card
                card = await ix.channel.send(embed=ws.embed(t), view=Card(self, t, ws.model))
                try:
                    await card.pin()
                except Exception:
                    await card.delete()
                    raise
                ws.archived = False
                ws.card = card.id
                await self.save(key, ws)
                if not key[0]:
                    await self.direct.set(ix, "ai")
                if old:
                    with suppress(nc.HTTPException):
                        await ix.channel.get_partial_message(old).delete()
                await ix.edit_original_message(content=t("ok"))
            except Exception:
                await ix.edit_original_message(content=t("failed"))

    @commands.Cog.listener()
    @managed
    async def on_message(self, msg):
        if msg.author.bot or msg.webhook_id or not msg.content.strip():
            return
        key = self.key(msg.channel, msg.author)
        if not key or (
            not key[0]
            and (
                not direct_text(msg, self.bot.settings.owner_id)
                or msg.content.lstrip().casefold().startswith("dot:")
            )
        ):
            return
        route = self.bindings.get(key[0], "ai", key[1])
        if route and not route.auto_chat:
            return
        async with self.locks[key]:
            # A previous reply can take minutes. Never hand a queued prompt to a
            # replacement binding, or process it after losing channel access.
            if (
                route is not self.bindings.get(key[0], "ai", key[1])
                or self.key(msg.channel, msg.author) != key
            ):
                return
            ws = await self.workspace_for(key)
            if not ws or ws.archived:
                return
            if ws.shared and (
                ws.model not in self.bot.settings.models
                or getattr(msg, "type", nc.MessageType.default)
                not in (nc.MessageType.default, nc.MessageType.reply)
            ):
                return
            if not ws.shared and isinstance(msg.channel, nc.TextChannel):
                return
            if not key[0] and not await self.direct.claim(msg, "ai"):
                return
            loc = await self.bot.storage.languages.get(
                key[0], msg.author.id, self.bot.settings.default
            )
            t = partial(tr, loc)
            try:
                await self.answer(msg.channel, key, ws, t, msg.content, ws.model)
            except Exception:
                with suppress(nc.HTTPException):
                    await msg.channel.send(t("failed"))

    async def answer(self, ch, key, ws, t, prompt, alias, redo=False):
        history = await self.history(key)
        turn = history.pop() if redo else Turn(None, prompt, [], 0, [])
        messages = [{"role": "system", "content": ws.persona}] if ws.persona else []
        for earlier in history:
            messages.extend(
                [
                    {"role": "user", "content": earlier.prompt},
                    {"role": "assistant", "content": earlier.reply["text"]},
                ]
            )
        messages.append({"role": "user", "content": turn.prompt})
        placeholder = await ch.send(t("thinking"))

        async def preview(text):
            await placeholder.edit(
                content=pages(text, "\n-# " + alias + " …")[0],
                allowed_mentions=nc.AllowedMentions.none(),
            )

        try:
            reply = await complete(self.bot.settings, alias, messages, preview)
            turn.versions.append(reply)
            turn.current = len(turn.versions) - 1
            if not redo and history:
                await self.remove_controls(ch, history[-1])
            if not redo:
                turn.messages = [placeholder.id]
            await self.render(ch, key, turn, t)
        except BaseException:
            with suppress(nc.HTTPException):
                await placeholder.delete()
            raise
        if redo:
            await placeholder.delete()

    async def remove_controls(self, ch, turn):
        with suppress(nc.NotFound):
            await ch.get_partial_message(turn.messages[-1]).edit(view=None)

    async def render(self, ch, key, turn, t):
        r = turn.reply
        suffix = "\n-# " + t(
            "metadata",
            model=r["model"],
            tokens=r["tokens"],
            seconds=r["seconds"],
            version=turn.current + 1,
            count=len(turn.versions),
        )
        chunks = pages(r["text"], suffix)
        ids = []
        for i, content in enumerate(chunks):
            view = (
                Reply(self, t, turn.current, len(turn.versions)) if i == len(chunks) - 1 else None
            )
            if i < len(turn.messages):
                mid = turn.messages[i]
                await ch.get_partial_message(mid).edit(
                    content=content, view=view, allowed_mentions=nc.AllowedMentions.none()
                )
            else:
                mid = (await ch.send(content, view=view)).id
            ids.append(mid)
        for mid in turn.messages[len(ids) :]:
            with suppress(nc.NotFound):
                await ch.get_partial_message(mid).delete()
        await self.db.execute(
            "INSERT OR REPLACE INTO turn VALUES(?,?,?,?,?,?,?,?)",
            (
                turn.id,
                *key,
                turn.prompt,
                json.dumps(turn.versions, ensure_ascii=False),
                turn.current,
                json.dumps(ids),
                self.bindings.get(key[0], "ai", key[1]) is not None,
            ),
        )

    @managed
    async def action(self, action, ix, persona=None, *, card=None):
        t = await personal(self.bot, ix)
        key = self.interaction_key(ix)
        if not key or self.locks[key].locked():
            return await ix.response.send_message(t("denied"), ephemeral=True)
        async with self.locks[key]:
            if not key[0] and (await self.direct.get(ix.user.id))[:2] != ("ai", ix.channel.id):
                return await ix.response.send_message(t("stale"), ephemeral=True)
            ws = await self.workspace_for(key)
            reply_action = action in ("retry", "other", "copy", "back", "next")
            if not ws or ws.archived:
                return await ix.response.send_message(t("denied"), ephemeral=True)
            if ws.shared:
                allowed = reply_action and (manager(ix) or owner(self.bot, ix))
            else:
                allowed = ws.creator == ix.user.id or (
                    key[0] and ix.channel.permissions_for(ix.user).manage_threads
                )
            if not allowed:
                return await ix.response.send_message(t("denied"), ephemeral=True)
            latest = await self.history(key, 1)
            expected = (latest[-1].messages[-1] if latest else None) if reply_action else ws.card
            if not expected or (card or ix.message.id) != expected:
                return await ix.response.send_message(t("stale"), ephemeral=True)
            if action == "role":
                return await ix.response.send_modal(
                    Form(
                        t("role"),
                        partial(self.action, "set_role", card=ws.card),
                        (t("role"), 1000, ws.persona),
                        module="ai",
                        action="role",
                    )
                )
            await ix.response.defer(ephemeral=True, with_message=True)
            try:
                if action in ("export", "copy"):
                    turns = latest if action == "copy" else await self.history(key, -1)
                    md = "\n\n".join(
                        f"## {t('prompt')}\n\n{x.prompt}\n\n## {x.reply['model']}\n\n{x.reply['text']}"
                        for x in turns
                    )
                    with nc.File(
                        BytesIO((md or t("nothing")).encode()), filename="conversation.md"
                    ) as file:
                        await ix.edit_original_message(file=file)
                    return
                if action in ("model", "other"):
                    alias = ix.data["values"][0]
                    if alias not in self.bot.settings.models:
                        raise ValueError
                if action in ("next", "back"):
                    turn = latest[-1]
                    turn.current += 1 if action == "next" else -1
                    if not 0 <= turn.current < len(turn.versions):
                        raise ValueError
                    await self.render(ix.channel, key, turn, t)
                elif action in ("retry", "other"):
                    alias = alias if action == "other" else latest[-1].reply["model"]
                    await self.answer(ix.channel, key, ws, t, None, alias, True)
                else:
                    if action == "clear":
                        if latest:
                            await self.remove_controls(ix.channel, latest[-1])
                        await self.db.execute(
                            "DELETE FROM turn WHERE guild=? AND thread=? AND shared=0", key
                        )
                    elif action == "archive":
                        if latest:
                            await self.remove_controls(ix.channel, latest[-1])
                        ws.archived = True
                        await ix.channel.get_partial_message(ws.card).edit(
                            embed=ws.embed(t), view=None
                        )
                        if key[0]:
                            await ix.channel.edit(archived=True)
                        else:
                            await self.direct.set(ix, "off")
                    elif action == "model":
                        ws.model = alias
                    elif action == "set_role":
                        ws.persona = persona
                    else:
                        raise ValueError
                    await self.save(key, ws)
                    if not ws.archived:
                        await ix.channel.get_partial_message(ws.card).edit(
                            embed=ws.embed(t), view=Card(self, t, ws.model)
                        )
                await ix.edit_original_message(content=t("ok"))
            except Exception:
                await ix.edit_original_message(content=t("failed"))
