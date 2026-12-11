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
from ..i18n import option, personal, slash
from ..lifecycle import managed
from ..ui.theme import display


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
        self.scope = bot.settings.inbox_guild, bot.settings.inbox_channel
        self.lock = asyncio.Lock()
        self.encoder = None
        self.encoding = asyncio.Lock()
        self.fallback = False

    def private(self, ch):
        return (
            isinstance(ch, nc.TextChannel)
            and (ch.guild.id, ch.id) == self.scope
            and not ch.permissions_for(ch.guild.default_role).view_channel
        )

    async def update(self, mid, body):
        tokens = words(body)
        if not tokens:
            await self.delete([mid])
            return
        await self.db.execute(
            """INSERT INTO note VALUES(?,?,?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET body=excluded.body,tokens=excluded.tokens,vector=excluded.vector
            WHERE guild=excluded.guild AND channel=excluded.channel""",
            (mid, *self.scope, body, " ".join(tokens), json.dumps(embed(tokens)).encode()),
        )

    async def delete(self, ids):
        await self.db.executemany(
            "DELETE FROM note WHERE guild=? AND channel=? AND id=?", [(*self.scope, i) for i in ids]
        )

    @commands.Cog.listener()
    @managed
    async def on_message(self, msg):
        if not msg.author.bot and not msg.webhook_id and self.private(msg.channel):
            async with self.lock:
                await self.update(msg.id, msg.content)

    @commands.Cog.listener()
    @managed
    async def on_raw_message_edit(self, event):
        if (event.guild_id, event.channel_id) != self.scope or "content" not in event.data:
            return
        async with self.lock:
            channel = self.bot.get_channel(event.channel_id)
            if not self.private(channel):
                return
            try:
                message = await channel.fetch_message(event.message_id)
            except nc.NotFound:
                return await self.delete([event.message_id])
            if not message.author.bot and not message.webhook_id:
                await self.update(message.id, message.content)

    @commands.Cog.listener()
    @managed
    async def on_raw_message_delete(self, event):
        if (event.guild_id, event.channel_id) == self.scope:
            async with self.lock:
                await self.delete([event.message_id])

    @commands.Cog.listener()
    @managed
    async def on_raw_bulk_message_delete(self, event):
        if (event.guild_id, event.channel_id) == self.scope:
            async with self.lock:
                await self.delete(event.message_ids)

    async def search(self, query):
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
                        return await self.ranked(tokens, vector)
                    except Exception:
                        # Re-score the entire scope consistently if a later batch fails.
                        self.fallback = True
                        self.encoder = None
        return await self.ranked(tokens, None)

    async def ranked(self, tokens, query_vector):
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
            (match, *self.scope, model, *self.scope),
        ) as cursor:
            while rows := await cursor.fetchmany(100):
                dense = {}
                if query_vector is not None:
                    dense, fresh = await asyncio.to_thread(self.encoder.score, rows, query_vector)
                    # An edit or deletion may have arrived while inference ran.
                    await self.db.executemany(
                        """INSERT OR REPLACE INTO note_embedding
                        SELECT id,?,? FROM note WHERE id=? AND guild=? AND channel=? AND body=?""",
                        [(model, blob, mid, *self.scope, body) for mid, body, blob in fresh],
                    )
                batch = await asyncio.to_thread(rank, rows, vector, dense)
                best = sorted(best + batch, reverse=True)[:5]
        return best

    def allowed(self, ix):
        if ix.guild_id != self.scope[0] or not self.private(ix.channel):
            return False
        permission = ix.channel.permissions_for(ix.user)
        resolved = getattr(ix, "permissions", permission)
        return all(p.view_channel and p.read_message_history for p in (permission, resolved))

    @slash("recall")
    @managed
    async def recall(self, ix: nc.Interaction, query: str = option("query", max_length=120)):
        await ix.response.defer(ephemeral=True)
        t = await personal(self.bot, ix)
        if not self.allowed(ix):
            return await ix.edit_original_message(content=t("denied"))
        try:
            results = []
            for _, mid, body in await self.search(query):
                # Suppress edits/deletes missed while the gateway was offline.
                try:
                    live = await ix.channel.fetch_message(mid)
                except nc.NotFound:
                    await self.delete([mid])
                    continue
                if live.content == body and not live.author.bot:
                    results.append(f"[{display(body, 120)}]({live.jump_url})")
            text = "\n\n".join(results) or t("nothing")
            if self.fallback:
                text += "\n-# " + t("embedding_fallback")
            if not self.allowed(ix):
                text = t("denied")
        except Exception:
            text = t("failed")
        await ix.edit_original_message(content=text)
