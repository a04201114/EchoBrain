"""Private, offline search. FTS and vector ranking share one scoped set of rows."""

import asyncio
import json
import math
import re
import unicodedata
from collections import Counter

import nextcord as nc
from nextcord.ext import commands

from ..embedding import LocalEncoder
from ..i18n import localized, option, personal, slash
from ..lifecycle import managed
from ..storage.bindings import Binding
from ..ui.recall_views import RecallView, empty_result
from .bindings import binding_command, guild_channel


def words(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    return re.findall(r"[ぁ-ヿ㐀-鿿]|[^\W_ぁ-ヿ㐀-鿿]+", text)


def embed(tokens):
    # A sparse, normalized local embedding of word and character n-grams.
    features = Counter(tokens)
    joined = " ".join(tokens)
    features.update(joined[i : i + 3] for i in range(len(joined) - 2))
    norm = math.sqrt(sum(n * n for n in features.values()))
    return {term: n / norm for term, n in features.items()}


def rank(rows, vector, dense):
    result = []
    for mid, body, position, blob, _ in rows:
        other = json.loads(blob)
        similarity = sum(n * other.get(term, 0) for term, n in vector.items())
        semantic = dense.get(mid, 0)
        if similarity >= 0.08 or position or semantic >= 0.35:
            result.append(
                (similarity + (1 / (1 + position) if position else 0) + max(0, semantic), mid, body)
            )
    return sorted(result, reverse=True)[:5]


class Knowledge(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.db = bot.storage.db
        self.bindings = bot.storage.bindings
        self.lock = asyncio.Lock()
        self.encoder = None
        self.encoding = asyncio.Lock()
        self.fallback = False

    def scope(self, guild):
        route = self.bindings.get(guild, "inbox")
        return (guild, route.channel) if route else None

    def private(self, ch):
        return (
            isinstance(ch, nc.TextChannel)
            and not ch.permissions_for(ch.guild.default_role).view_channel
        )

    @slash("inbox")
    async def inbox(self, ix: nc.Interaction):
        pass

    @inbox.subcommand(**localized("bind"))
    async def bind(self, ix: nc.Interaction):
        await self.configure(ix, "bind")

    @inbox.subcommand(**localized("unbind"))
    async def unbind(self, ix: nc.Interaction):
        await self.configure(ix, "unbind")

    @inbox.subcommand(**localized("status"))
    async def status(self, ix: nc.Interaction):
        await self.configure(ix, "status")

    @binding_command("inbox")
    async def configure(self, ix, t, action):
        async with self.lock:
            guild = ix.guild_id
            here = guild, ix.channel.id
            if action == "bind":
                if not self.private(ix.channel) or not self.readable(ix):
                    return t("inbox_private")
                if not await self.bindings.set(guild, "inbox", Binding(ix.channel.id)):
                    return t("binding_conflict")
            elif self.scope(guild) != here:
                return t("inbox_unbound")
            elif action == "unbind":
                await self.bindings.set(guild, "inbox", None)
                return t("inbox_unbound")
            if not self.private(ix.channel) or not self.readable(ix):
                return t("inbox_private")
            return t("inbox_bound")

    async def update(self, mid, body, scope=None):
        scope = scope or self.scope(self.bot.settings.inbox_guild)
        if not scope:
            return
        tokens = words(body)
        if not tokens:
            await self.delete([mid], scope)
            return
        await self.db.execute(
            """INSERT INTO note VALUES(?,?,?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET body=excluded.body,tokens=excluded.tokens,vector=excluded.vector
            WHERE guild=excluded.guild AND channel=excluded.channel""",
            (mid, *scope, body, " ".join(tokens), json.dumps(embed(tokens)).encode()),
        )

    async def delete(self, ids, scope=None):
        scope = scope or self.scope(self.bot.settings.inbox_guild)
        if not scope:
            return
        await self.db.executemany(
            "DELETE FROM note WHERE guild=? AND channel=? AND id=?", [(*scope, i) for i in ids]
        )

    @commands.Cog.listener()
    @managed
    async def on_message(self, msg):
        ch = msg.channel
        if msg.author.bot or msg.webhook_id or not isinstance(ch, nc.TextChannel):
            return
        scope = ch.guild.id, ch.id
        if scope == self.scope(ch.guild.id):
            async with self.lock:
                if scope == self.scope(ch.guild.id) and self.private(ch):
                    await self.update(msg.id, msg.content, scope)

    @commands.Cog.listener()
    @managed
    async def on_raw_message_edit(self, event):
        scope = event.guild_id, event.channel_id
        if scope != self.scope(event.guild_id) or "content" not in event.data:
            return
        async with self.lock:
            channel = self.bot.get_channel(event.channel_id)
            if (
                scope != self.scope(event.guild_id)
                or not self.private(channel)
                or (channel.guild.id, channel.id) != scope
            ):
                return
            try:
                message = await channel.fetch_message(event.message_id)
            except nc.NotFound:
                return await self.delete([event.message_id], scope)
            if not message.author.bot and not message.webhook_id:
                await self.update(message.id, message.content, scope)

    @commands.Cog.listener()
    @managed
    async def on_raw_message_delete(self, event):
        await self.deleted(event, [event.message_id])

    @commands.Cog.listener()
    @managed
    async def on_raw_bulk_message_delete(self, event):
        await self.deleted(event, event.message_ids)

    async def deleted(self, event, ids):
        scope = event.guild_id, event.channel_id
        if scope == self.scope(event.guild_id):
            async with self.lock:
                if scope == self.scope(event.guild_id):
                    await self.delete(ids, scope)

    async def search(self, query, scope=None):
        scope = scope or self.scope(self.bot.settings.inbox_guild)
        if not scope:
            return []
        tokens = words(query)
        if not tokens:
            return []
        folder = self.bot.settings.embedding_dir
        if folder and not self.fallback:
            async with self.encoding:
                if not self.fallback:
                    try:
                        if self.encoder is None:
                            self.encoder = await asyncio.to_thread(LocalEncoder, folder)
                        vector = await asyncio.to_thread(self.encoder.encode, query)
                        return await self.ranked(tokens, vector, scope)
                    except Exception:
                        # Re-score the entire scope consistently if a later batch fails.
                        self.fallback = True
                        self.encoder = None
        return await self.ranked(tokens, None, scope)

    async def ranked(self, tokens, query_vector, scope):
        model = self.encoder.fingerprint if query_vector is not None else None
        match = " OR ".join(f'"{w}"' for w in dict.fromkeys(tokens))
        vector = embed(tokens)
        best = []
        async with self.db.execute(
            """
            WITH hits AS (
                SELECT rowid AS mid,row_number() OVER(ORDER BY rank) AS pos
                FROM note_fts WHERE note_fts MATCH ? AND rowid IN
                (SELECT id FROM note WHERE guild=? AND channel=?)
            )
            SELECT n.id,n.body,pos,n.vector,e.vector FROM note n LEFT JOIN hits ON n.id=mid
            LEFT JOIN note_embedding e ON n.id=e.id AND e.model=?
            WHERE guild=? AND channel=?""",
            (match, *scope, model, *scope),
        ) as cursor:
            while rows := await cursor.fetchmany(100):
                dense = {}
                if query_vector is not None:
                    dense, fresh = await asyncio.to_thread(self.encoder.score, rows, query_vector)
                    # An edit or deletion may have arrived while inference ran.
                    await self.db.executemany(
                        """INSERT OR REPLACE INTO note_embedding
                        SELECT id,?,? FROM note WHERE id=? AND guild=? AND channel=? AND body=?""",
                        [(model, blob, mid, *scope, body) for mid, body, blob in fresh],
                    )
                batch = await asyncio.to_thread(rank, rows, vector, dense)
                best = sorted(best + batch, reverse=True)[:5]
        return best

    def allowed(self, ix, route=None):
        return (
            guild_channel(ix)
            and (route is None or route is self.bindings.get(ix.guild_id, "inbox"))
            and self.scope(ix.guild_id) == (ix.guild_id, ix.channel.id)
            and self.private(ix.channel)
            and self.readable(ix)
        )

    def readable(self, ix):
        permission = ix.channel.permissions_for(ix.user)
        resolved = getattr(ix, "permissions", permission)
        return all(p.view_channel and p.read_message_history for p in (permission, resolved))

    async def verified_note(self, ix, route, mid, body):
        """Return only a live, unchanged hit. Repair missed edits for the next search."""
        if not self.allowed(ix, route):
            return None
        scope = ix.guild_id, ix.channel.id
        try:
            live = await ix.channel.fetch_message(mid)
        except nc.NotFound:
            live = None
        # All gateway writers and rebindings use this lock. A newer event may
        # have arrived during the fetch, including a deletion of the entire note.
        async with self.lock:
            rows = await self.db.execute_fetchall(
                "SELECT 1 FROM note WHERE guild=? AND channel=? AND id=? AND body=?",
                (*scope, mid, body),
            )
            if not rows or not self.allowed(ix, route):
                return None
            if live is None or live.author.bot or live.webhook_id:
                await self.delete([mid], scope)
            elif live.content != body:
                await self.update(mid, live.content, scope)
            else:
                return live
        return None

    @slash("recall")
    @managed
    async def recall(self, ix: nc.Interaction, query: str = option("query", max_length=120)):
        await ix.response.defer(ephemeral=True)
        t = await personal(self.bot, ix)
        scope = self.scope(ix.guild_id)
        if guild_channel(ix) and not scope:
            return await ix.edit_original_message(content=t("inbox_unbound"))
        if not self.allowed(ix):
            return await ix.edit_original_message(content=t("denied"))
        route = self.bindings.get(ix.guild_id, "inbox")

        try:
            results = []
            for _, mid, body in await self.search(query, scope):
                if live := await self.verified_note(ix, route, mid, body):
                    results.append((mid, body, live.jump_url))
            if not self.allowed(ix, route):
                return await ix.edit_original_message(content=t("denied"))
            view = RecallView(self, ix, t, results) if results else None
            await ix.edit_original_message(
                embed=view.embed if view else empty_result(self, t), view=view
            )
        except Exception:
            await ix.edit_original_message(content=t("failed"))
