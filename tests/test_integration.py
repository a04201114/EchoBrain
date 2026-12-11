"""No login. Use the installed commands, native views, SQLite and real local Opus."""

import asyncio
import json
import sys
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import pytest

from echobrain.bootstrap import Settings, application
from echobrain.music.sources import bilibili as b
from echobrain.music.sources.local import make_demo
from echobrain.music.tracks import MediaError, subprocess_output


async def test_slash_to_opus(tmp_path):
    folder = tmp_path / "media" / "1"
    folder.mkdir(parents=True)
    make_demo(folder / "tone.wav")
    async with application(Settings(tmp_path / "db", tmp_path / "media")) as bot:
        voice = Mock(disconnect=AsyncMock())
        room = NS(connect=AsyncMock(return_value=voice), id=9)
        voice.channel = room
        text = NS(send=AsyncMock(), id=5)
        text.send.return_value = NS(id=2, channel=text, edit=AsyncMock())
        ix = NS(
            guild=NS(id=1, voice_client=None),
            guild_id=1,
            channel=text,
            user=NS(id=4, voice=NS(channel=room)),
            response=NS(is_done=lambda: True, defer=AsyncMock()),
            is_expired=lambda: False,
            edit_original_message=AsyncMock(),
        )
        m = bot.music
        await m.play.callback(m, ix, "tone")
        assert ix.edit_original_message.await_args.kwargs["content"] == "已加入 1 首。"
        async with asyncio.timeout(5):
            while not voice.play.called:
                await asyncio.sleep(0.02)
        source = voice.play.call_args.args[0]
        assert source.is_opus() and source.read()
        await m.playlist.callback(m, ix, "save", "test")
        await m.playlist.callback(m, ix, "load", "test")
        assert len(m.players[1].state.waiting) == 1
        await m.on_guild_remove(ix.guild)
        assert not m.players and not m.workers and not m.panels
        assert source._closed
        voice.disconnect.assert_awaited_once_with(force=True)


async def test_bounded_subprocess_and_warning_guard():
    with pytest.raises(MediaError):
        await subprocess_output(sys.executable, "-c", "print('x'*2000000)", timeout=3, limit=100)
    with pytest.raises(MediaError):
        await subprocess_output(
            sys.executable,
            "-c",
            "import sys;print('supporter-only',file=sys.stderr)",
            timeout=3,
            warning_check=b.permitted_metadata_warning,
        )


async def test_mock_cdn(tmp_path, monkeypatch):
    raw = b"0000ftyp0000"

    async def chunks(size):
        yield raw

    response = NS(status=200, content_length=len(raw), headers={}, content=NS(iter_chunked=chunks))
    request = AsyncMock()
    request.__aenter__.return_value = response
    session = AsyncMock()
    session.__aenter__.return_value = NS(get=Mock(return_value=request))
    factory = Mock(return_value=session)
    monkeypatch.setattr(b.aiohttp, "ClientSession", factory)
    monkeypatch.setattr(b.aiohttp, "TCPConnector", Mock())
    monkeypatch.setattr(
        "echobrain.music.sources.local.subprocess_output",
        AsyncMock(
            return_value=json.dumps(
                {"streams": [{"codec_type": "audio"}], "format": {"duration": "4"}}
            ).encode()
        ),
    )

    async def fetch():
        return await b.download_public_audio(
            "https://audio.bilivideo.com/tone.m4s",
            tmp_path / "sound",
            suffixes=b.CDN_SUFFIXES,
            demuxer="mov",
        )

    try:
        response.content_length = None
        monkeypatch.setattr(b, "MAX_LOCAL_BYTES", 8)
        with pytest.raises(MediaError):
            await fetch()
        (tmp_path / "sound").unlink()
        monkeypatch.setattr(b, "MAX_LOCAL_BYTES", 64)
        assert (await fetch())[1] == 4
        assert not factory.call_args.kwargs["trust_env"]
        assert not session.__aenter__.return_value.get.call_args.kwargs["allow_redirects"]
        response.status = 302
        with pytest.raises(MediaError):
            await fetch()
    finally:
        (tmp_path / "sound").unlink(missing_ok=True)
