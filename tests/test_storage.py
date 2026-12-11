import asyncio

import pytest

from echobrain.music.playlists import decode
from echobrain.music.tracks import MediaError, Track
from echobrain.storage.repositories import Storage

tracks = (
    Track("local", "tone", "not stored"),
    Track("youtube", "synthetic01", "synthetic"),
    Track("bilibili", "BVabcdefghij", "synthetic"),
)


async def test_durable_and_isolated(tmp_path):
    s = await Storage.open(tmp_path)
    try:
        await s.languages.set("user", 2, "ja")
        await s.languages.set("guild", 2, "en-US")
        await s.playlists.save(2, "cafe\u0301", tracks)
        await s.playlists.save(3, "café", tracks[:1])
        with pytest.raises(MediaError):
            await s.playlists.save(2, "café", tracks[:1])
    finally:
        await s.close()
    s = await Storage.open(tmp_path)
    try:
        assert await s.languages.get(2, 2) == "ja"
        assert await s.languages.get(2) == "en-US"
        assert await s.languages.get(3) == "zh-TW"
        assert await s.playlists.names(2) == ("café",)
        assert [t.title for t in await s.playlists.load(2, "café")] == [t.value for t in tracks]
        await s.playlists.delete(3, "café")
        with pytest.raises(MediaError):
            await s.playlists.load(3, "café")
        assert len(await s.playlists.load(2, "café")) == 3
    finally:
        await s.close()


async def test_capacity_and_validation(tmp_path):
    s = await Storage.open(tmp_path)
    try:
        for name, items in [
            (" ", tracks),
            ("x\x00y", tracks),
            ("x" * 33, tracks),
            ("x", ()),
            ("x", tracks * 7),
            ("x", (Track("local", "../bad", "x"),)),
        ]:
            with pytest.raises(MediaError):
                await s.playlists.save(1, name, items)
        saved = await asyncio.gather(
            *(s.playlists.save(1, str(n), tracks) for n in range(16)), return_exceptions=True
        )
        assert sum(isinstance(x, MediaError) for x in saved) == 4
        assert len(await s.playlists.names(1)) == 12
    finally:
        await s.close()


@pytest.mark.parametrize(
    "blob",
    [
        b"{}",
        b"[]",
        b'[{"kind":"local","value":"../a"}]',
        b'[{"kind":"youtube","value":2}]',
        b'[{"kind":"other","value":"x"}]',
        b'[{"kind":"local","value":"a","title":"bad"}]',
        b"0" * 96001,
    ],
)
def test_corrupt(blob):
    with pytest.raises(MediaError):
        decode(blob)
