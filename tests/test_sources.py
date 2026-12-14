import json
import sys
from unittest.mock import AsyncMock

import pytest

from echobrain.music.player import OpusSource
from echobrain.music.sources import bilibili as b
from echobrain.music.sources import local, parse, resolve
from echobrain.music.sources import youtube as y
from echobrain.music.tracks import MAX_LOCAL_BYTES, MediaError, Track, subprocess_output

YT = "synthetic01"
BV = "BVabcdefghij"
AV = "av42"
GOOGLE = "https://audio.googlevideo.com/videoplayback"
BILI = "https://audio.bilivideo.com/demo.m4s"
INFO = dict(
    id=BV,
    extractor_key="BiliBili",
    title="tone",
    duration=10,
    vcodec="none",
    acodec="aac",
    ext="m4a",
    protocol="https",
    url=BILI,
)


def blob(data):
    return json.dumps(data).encode()


@pytest.mark.parametrize(
    "prefix",
    ["https://youtu.be/", "https://www.youtube.com/watch?v=", "https://m.youtube.com/shorts/"],
)
def test_youtube_forms(prefix, tmp_path):
    assert parse(prefix + YT, tmp_path) == Track("youtube", YT, YT)


@pytest.mark.parametrize(
    "bad",
    [
        "http://youtu.be/" + YT,
        "https://youtu.be:443/" + YT,
        "https://youtu.be.invalid/" + YT,
        "https://@youtu.be/" + YT,
        "https://youtu.be/" + YT + "/x",
        "https://youtube.com/watch?v=" + YT + "&v=",
        "https://youtube.com/watch?v=" + YT + "&v=" + YT,
        "https://youtu.be/" + YT + "\n",
        "https://youtu.be/abc",
        "https://www.bilibili.com/video/av01",
        "https://b23.tv/" + BV,
        b.CANONICAL + BV + "?p=2",
        b.CANONICAL + AV + "/part",
        b.CANONICAL + BV + "_p1",
        "https://bilibili.com.invalid/video/" + BV,
    ],
)
def test_invalid_urls(bad, tmp_path):
    with pytest.raises(MediaError):
        parse(bad, tmp_path)


def test_bilibili_metadata(tmp_path):
    for ident in (AV, BV):
        assert parse(b.CANONICAL + ident + "/?foo=1", tmp_path).value == ident
        assert b.extract_bilibili_audio(
            blob(INFO | dict(original_url=b.CANONICAL + ident)), ident
        ) == (BILI, "tone")
    with pytest.raises(MediaError):
        b.extract_bilibili_audio(blob(INFO), AV)
    assert not b.permitted_metadata_warning(b"supporter-only, preview will be extracted")
    assert b.permitted_metadata_warning(b"subtitles unavailable")


@pytest.mark.parametrize(
    "patch",
    [
        dict(duration=True),
        dict(duration=901),
        dict(duration=0),
        dict(entries=[]),
        dict(has_drm=True),
        dict(availability="needs_auth"),
        dict(is_preview=True),
        dict(age_limit=18),
        dict(fragments=[{}]),
        dict(live_status="is_live"),
        dict(_type="playlist"),
    ],
)
def test_public_only(patch):
    with pytest.raises(MediaError):
        b.extract_bilibili_audio(blob(INFO | patch), BV)
    with pytest.raises(MediaError):
        y.extract_audio_info(blob(dict(url=GOOGLE, duration=5) | patch))


def test_cdn_selection():
    assert y.extract_audio_info(blob(dict(url=GOOGLE, duration=5, title="tone"))) == (
        GOOGLE,
        "tone",
    )
    bad = "https://cdn.invalid/a.m4s"
    alternate = INFO | dict(url=bad, formats=[INFO, INFO | dict(has_drm=True)])
    assert b.select_bilibili_audio(blob(alternate), BV) == (BILI, "tone")
    for patch in (
        dict(protocol="http"),
        dict(fragments=[{}]),
        dict(url=bad),
        dict(vcodec="avc"),
        dict(is_preview=True),
    ):
        with pytest.raises(MediaError):
            b.select_bilibili_audio(blob(alternate | dict(formats=[INFO | patch])), BV)
    for url in (GOOGLE, BILI):
        fn = y.google_audio_url if url == GOOGLE else b.audio_url
        for invalid in (
            url + "#x",
            url.replace("https://", "https://x@"),
            url.replace("https", "http"),
            url.replace(".com/", ".com.bad/"),
            url.replace(".com/", ".com:443/"),
            "file:///x",
        ):
            with pytest.raises(MediaError):
                fn(invalid)


def test_full_content_and_container():
    assert b.complete_audio_length(206, 42, "bytes 0-41/42") == 42
    for args in [
        (206, 42, None),
        (206, 42, "bytes 1-42/43"),
        (302, 42, None),
        (200, 0, None),
        (200, MAX_LOCAL_BYTES + 1, None),
    ]:
        with pytest.raises(MediaError):
            b.complete_audio_length(*args)
    assert b.audio_container(b"0000ftyp0000") == "mov"
    assert b.audio_container(bytes.fromhex("1a45dfa3")) == "matroska"
    with pytest.raises(MediaError):
        b.audio_container(b"#EXTM3U")


async def test_dns_guard():
    resolver = b.PublicCDNResolver(b.CDN_SUFFIXES)
    try:
        resolver.inner.resolve = AsyncMock(
            return_value=[{"host": "2606:4700:4700::1111"}, {"host": "127.0.0.1"}]
        )
        for host, port in [("a.bilivideo.com", 443), ("a.bilivideo.com", 80), ("bad.invalid", 443)]:
            with pytest.raises(OSError):
                await resolver.resolve(host, port)
        for ip in ("::1", "::ffff:127.0.0.1", "169.254.0.1", "10.0.0.1", "224.0.0.1"):
            assert not b.public_ip(ip)
    finally:
        await resolver.close()


async def test_search(monkeypatch):
    entry = dict(ie_key="Youtube", id=YT, title="first", duration=1)
    entries = [
        entry | dict(duration=901),
        entry | dict(availability="premium_only"),
        entry,
        entry,
        entry | dict(id="synthetic02", title="second"),
    ]
    call = AsyncMock(return_value=blob(dict(extractor_key="YoutubeSearch", entries=entries)))
    monkeypatch.setattr(y, "subprocess_output", call)
    result = await y.search_youtube("--fixture")
    assert [r.title for r in result] == ["first", "second"]
    assert call.await_args.args[-2:] == ("--", "ytsearch20:--fixture")
    assert "--ignore-config" in call.await_args.args
    for query in (" ", "x" * 121, "x\ny"):
        with pytest.raises(MediaError):
            await y.search_youtube(query)
    with pytest.raises(MediaError):
        y.public_search_results(b"0" * 524289)


async def test_youtube_download_guard(monkeypatch, tmp_path):
    info = INFO | dict(extractor_key="Youtube", id=YT, url=GOOGLE)
    metadata = AsyncMock(return_value=blob(info))
    download = AsyncMock(return_value=("options", 8))
    monkeypatch.setattr(y.shutil, "which", lambda _: "deno")
    monkeypatch.setattr(y, "subprocess_output", metadata)
    monkeypatch.setattr(y, "download_public_audio", download)
    result = await resolve(Track("youtube", YT, YT), tmp_path, tmp_path / "sound")
    assert result[1:] == ("tone", "options", 8)
    assert download.await_args.kwargs["suffixes"] == (".googlevideo.com",)
    assert metadata.await_args.args[-1] == "https://www.youtube.com/watch?v=" + YT
    metadata.return_value = blob(info | dict(id="synthetic02"))
    with pytest.raises(MediaError):
        await resolve(Track("youtube", YT, YT), tmp_path, tmp_path / "sound")
    assert download.await_count == 1


def test_local_device_names():
    import os

    assert not local._reserved("tone")
    for name in ("CON", "nul", "Com1", "LPT9"):
        assert local._reserved(name) == (os.name == "nt")


def test_local_file_safety(tmp_path):
    path = tmp_path / "tone.wav"
    path.touch()
    for raw in ("tone", "../tone", "tone.wav", "tone/", "a" * 65, ""):
        with pytest.raises(MediaError):
            local.local_path(tmp_path, raw)
    with path.open("wb") as f:
        f.truncate(MAX_LOCAL_BYTES + 1)
    with pytest.raises(MediaError):
        local.local_path(tmp_path, "tone")
    path.write_bytes(b"x")
    mp3 = tmp_path / "tone.mp3"
    mp3.write_bytes(b"x")
    with pytest.raises(MediaError):
        local.local_path(tmp_path, "tone")
    mp3.unlink()
    (tmp_path / "alias.wav").hardlink_to(path)
    with pytest.raises(MediaError):
        local.local_path(tmp_path, "alias")


async def test_ffmpeg_opus(tmp_path):
    local.make_demo(tmp_path / "tone.wav")
    track = parse("tone", tmp_path)
    path, _, options, duration = await resolve(track, tmp_path, tmp_path / "unused")
    assert duration == pytest.approx(8)
    assert "-protocol_whitelist file,pipe" in options
    source = OpusSource(path, options, 0, 80)
    try:
        assert source.is_opus()
        packets = list(iter(source.read, b""))
        assert 390 <= len(packets) <= 410
    finally:
        source.cleanup()
        source.cleanup()


async def test_timeout():
    with pytest.raises(MediaError):
        await subprocess_output(sys.executable, "-c", "import time;time.sleep(2)", timeout=0.05)
