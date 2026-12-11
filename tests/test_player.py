import asyncio
from unittest.mock import AsyncMock, Mock

import pytest

from echobrain.music.player import Player
from echobrain.music.tracks import MediaError, Track


def track(n):
    return Track("local", n, n)


async def wait_for(predicate):
    async with asyncio.timeout(3):
        while not predicate():
            await asyncio.sleep(0.005)


@pytest.fixture
async def player(tmp_path):
    async def resolve(t, folder, path):
        path.write_bytes(b"synthetic")
        if t.value == "bad":
            raise MediaError("bad")
        return path, t.title, "", 20

    p = Player(
        Mock(disconnect=AsyncMock()),
        tmp_path,
        resolver=resolve,
        source_factory=Mock(side_effect=lambda *args: Mock(packets=1)),
    )
    try:
        yield p
    finally:
        await p.close()


async def test_skip_volume_cleanup_and_stale_after(player):
    p = player
    p.enqueue((track("a"), track("b")))
    await wait_for(lambda: p.voice.play.call_count == 1)
    first = p.voice.play.call_args
    path = p._source.call_args.args[0]
    p.control("pause")
    p.control("down")
    await wait_for(lambda: p.voice.play.call_count == 2)
    assert p._source.call_args.args[-1] == 90
    assert p.state.snapshot().paused and path.exists()
    p.control("pause")
    p.control("skip")
    await wait_for(lambda: p.voice.play.call_count == 3)
    assert not path.exists()
    first.args[0].cleanup.assert_called_once()
    first.kwargs["after"](None)
    await asyncio.sleep(0.01)
    assert p.state.current == track("b")
    path = p._source.call_args.args[0]
    await p.close()
    assert not path.exists() and not p.state.current and not p.state.waiting
    p.voice.disconnect.assert_awaited_once_with(force=True)


async def test_cancel_during_load(player):
    started = asyncio.Event()
    cancelled = asyncio.Event()
    paths = []
    original = player._resolve

    async def slow(track, folder, path):
        if track.value == "slow":
            paths.append(path)
            path.write_bytes(b"partial")
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()
        return await original(track, folder, path)

    player._resolve = slow
    player.enqueue((track("slow"), track("good")))
    await asyncio.wait_for(started.wait(), 2)
    player.control("skip")
    await wait_for(lambda: player.voice.play.called)
    assert cancelled.is_set() and not paths[0].exists()
    assert player.state.current.value == "good"


async def test_failures_not_repeated(player):
    player.control("repeat")
    player.enqueue((track("bad"), track("ok")))
    await wait_for(lambda: player.voice.play.called)
    assert player.state.current.value == "ok"
    player.voice.play.call_args.kwargs["after"](RuntimeError())
    await wait_for(lambda: player.state.current is None)
    assert player.error


async def test_instant_skip_and_atomic_add(player):
    player.enqueue((track("first"), track("second")))
    player.control("skip")
    await wait_for(lambda: player.voice.play.called)
    assert player.state.current.value == "second"
    for items in ((track("valid"), track("../invalid")), (track("a"),) * 21):
        with pytest.raises(MediaError):
            player.enqueue(items)
        assert not player.state.waiting
    player.voice.play.call_args.kwargs["after"](None)
    await wait_for(lambda: player.state.current is None)
    assert player.state.snapshot().has_previous
