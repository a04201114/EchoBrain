from importlib.resources import files
from pathlib import Path

import aiosqlite

from ..music.playlists import MAX_LISTS, MAX_STORE_BYTES, clean_name, decode, encode
from ..music.tracks import MediaError, Track
from ..settings import LANGUAGES
from .bindings import Bindings
from .direct import Direct


class Languages:
    def __init__(self, db):
        self.db = db

    async def set(self, scope: str, subject: int, locale: str):
        if scope not in ("guild", "user") or locale not in LANGUAGES:
            raise ValueError("Unsupported preference")
        await self.db.execute(
            "INSERT OR REPLACE INTO languages VALUES(?,?,?)", (scope, subject, locale)
        )

    async def get(self, guild: int | None, user: int | None = None, default: str = "zh-TW") -> str:
        rows = await self.db.execute_fetchall(
            """SELECT locale FROM languages WHERE (scope='user' AND subject=?)
            OR (scope='guild' AND subject=?) ORDER BY scope='user' DESC LIMIT 1""",
            (user, guild),
        )
        return rows[0][0] if rows else default


class Playlists:
    def __init__(self, db):
        self.db = db

    async def names(self, guild: int) -> tuple[str, ...]:
        rows = await self.db.execute_fetchall(
            "SELECT name FROM playlists WHERE guild=? ORDER BY name", (guild,)
        )
        return tuple(r[0] for r in rows)

    async def save(self, guild: int, name: str, tracks: tuple[Track, ...]):
        name = clean_name(name)
        payload = encode(tracks)
        # Atomic even when two interactions arrive at the limit.
        cur = await self.db.execute(
            """INSERT OR IGNORE INTO playlists(guild,name,tracks)
            SELECT ?,?,? WHERE (SELECT count(*)<? AND COALESCE(sum(length(tracks)),0)+?<=?
             FROM playlists WHERE guild=?)""",
            (guild, name, payload, MAX_LISTS, len(payload), MAX_STORE_BYTES, guild),
        )
        if cur.rowcount != 1:
            raise MediaError("playlist_limit")
        return len(tracks)

    async def load(self, guild: int, name: str) -> tuple[Track, ...]:
        rows = await self.db.execute_fetchall(
            "SELECT tracks FROM playlists WHERE guild=? AND name=?", (guild, clean_name(name))
        )
        if not rows:
            raise MediaError("missing")
        return decode(rows[0][0])

    async def delete(self, guild: int, name: str):
        cur = await self.db.execute(
            "DELETE FROM playlists WHERE guild=? AND name=?", (guild, clean_name(name))
        )
        if cur.rowcount != 1:
            raise MediaError("missing")


class Storage:
    def __init__(self, db):
        self.db = db
        self.languages = Languages(db)
        self.playlists = Playlists(db)
        self.direct = Direct(db)
        self.bindings = Bindings(db)

    @classmethod
    async def open(cls, folder: Path):
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "echobrain.sqlite3"
        if (
            folder.is_symlink()
            or folder.is_junction()
            or path.is_symlink()
            or (path.exists() and (not path.is_file() or path.stat().st_nlink != 1))
        ):
            raise ValueError("Unsafe database location")
        db = await aiosqlite.connect(path, isolation_level=None)
        try:
            version = (await db.execute_fetchall("PRAGMA user_version"))[0][0]
            if version > 6:
                raise ValueError("Unsupported database version")
            if version < 1:
                await db.executescript(
                    files(__package__)
                    .joinpath("migrations", "001_initial.sql")
                    .read_text(encoding="utf-8")
                )
            if version < 2:
                await db.executescript(
                    files(__package__)
                    .joinpath("migrations", "002_integrations.sql")
                    .read_text(encoding="utf-8")
                )
            if version < 3:
                await db.executescript(
                    files(__package__)
                    .joinpath("migrations", "003_direct.sql")
                    .read_text(encoding="utf-8")
                )
            if version < 4:
                await db.executescript(
                    files(__package__)
                    .joinpath("migrations", "004_bindings.sql")
                    .read_text(encoding="utf-8")
                )
            if version < 5:
                await db.executescript(
                    files(__package__)
                    .joinpath("migrations", "005_dotmail.sql")
                    .read_text(encoding="utf-8")
                )
            if version < 6:
                await db.executescript(
                    files(__package__)
                    .joinpath("migrations", "006_mail_receipts.sql")
                    .read_text(encoding="utf-8")
                )
            return cls(db)
        except BaseException:
            await db.close()
            raise

    async def close(self):
        await self.db.close()
