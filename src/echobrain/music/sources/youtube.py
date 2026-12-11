import json
import shutil
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from ..tracks import MAX_DURATION, VIDEO_ID, MediaError, Track, subprocess_output
from .bilibili import download_public_audio


@dataclass(frozen=True)
class SearchResult:
    video_id: str
    title: str
    channel: str


def public_search_results(blob: bytes) -> tuple[SearchResult, ...]:
    try:
        if len(blob) > 512 * 1024:
            raise ValueError
        data = json.loads(blob)
        entries = data["entries"]
        if data.get("extractor_key") != "YoutubeSearch" or not isinstance(entries, list):
            raise ValueError
    except (ValueError, KeyError, TypeError, AttributeError):
        raise MediaError("YouTube 搜尋回覆格式錯誤。") from None
    results = []
    seen = set()
    for entry in entries[:20]:
        if not isinstance(entry, dict) or entry.get("ie_key") != "Youtube":
            continue
        ident, title = entry.get("id"), entry.get("title")
        if (
            not isinstance(ident, str)
            or not VIDEO_ID.fullmatch(ident)
            or ident in seen
            or not isinstance(title, str)
            or not title.strip()
        ):
            continue
        duration = entry.get("duration")
        if (
            duration is not None
            and (type(duration) not in (int, float) or not 0 < duration <= MAX_DURATION)
            or entry.get("live_status") in ("is_live", "is_upcoming", "post_live")
            or entry.get("availability") not in (None, "public")
            or entry.get("has_drm")
            or entry.get("is_preview")
            or entry.get("is_live")
            or (
                entry.get("age_limit") is not None
                and (type(entry["age_limit"]) not in (int, float) or entry["age_limit"] >= 18)
            )
        ):
            continue
        channel = entry.get("channel") or entry.get("uploader")
        channel = channel.strip() if isinstance(channel, str) else ""
        results.append(SearchResult(ident, title.strip()[:160], (channel or "—")[:100]))
        seen.add(ident)
        if len(results) == 10:
            break
    return tuple(results)


async def search_youtube(query: str) -> tuple[SearchResult, ...]:
    if (
        not query.strip()
        or not 1 <= len(query) <= 120
        or any(unicodedata.category(ch) == "Cc" for ch in query)
    ):
        raise MediaError("搜尋關鍵字請輸入 1 到 120 個字，不含控制字元。")
    try:
        data = await subprocess_output(
            sys.executable,
            "-m",
            "yt_dlp",
            "--ignore-config",
            "--no-cache-dir",
            "--no-plugin-dirs",
            "--use-extractors",
            "youtube:search",
            "--no-geo-bypass",
            "--proxy",
            "",
            "--flat-playlist",
            "--skip-download",
            "--dump-single-json",
            "--socket-timeout",
            "8",
            "--retries",
            "0",
            "--extractor-retries",
            "0",
            "--",
            f"ytsearch20:{query}",
            timeout=19,
            limit=512 * 1024,
        )
    except MediaError:
        raise MediaError("YouTube 搜尋暫時失敗，請稍後再試。") from None
    return public_search_results(data)


def youtube_id(raw: str) -> str:
    if (
        not isinstance(raw, str)
        or len(raw) > 1000
        or not raw.isascii()
        or any(ord(c) <= 32 for c in raw)
    ):
        raise MediaError("請使用單支影片的 HTTPS YouTube 連結。")
    try:
        url = urlsplit(raw)
        if url.scheme != "https" or url.netloc.lower() not in {
            "youtube.com",
            "www.youtube.com",
            "m.youtube.com",
            "youtu.be",
        }:
            raise ValueError
        if url.netloc.lower() == "youtu.be":
            value = url.path.removeprefix("/")
        elif url.path == "/watch":
            values = parse_qs(url.query, keep_blank_values=True, max_num_fields=20).get("v", [])
            value = values[0] if len(values) == 1 else ""
        elif url.path.startswith("/shorts/"):
            value = url.path.removeprefix("/shorts/")
        else:
            value = ""
        if not VIDEO_ID.fullmatch(value):
            raise ValueError
    except ValueError:
        raise MediaError("請使用單支影片的 HTTPS YouTube 連結。") from None
    return value


def google_audio_url(raw: object) -> str:
    if (
        not isinstance(raw, str)
        or not raw.isascii()
        or len(raw) > 8192
        or any(ord(c) <= 32 for c in raw)
    ):
        raise MediaError("找不到允許的 YouTube 音訊來源。")
    try:
        url = urlsplit(raw)
        if (
            url.scheme == "https"
            and url.hostname
            and url.hostname.endswith(".googlevideo.com")
            and not url.fragment
            and url.netloc.lower() == url.hostname
            and url.path == "/videoplayback"
        ):
            return raw
    except ValueError:
        pass
    raise MediaError("找不到允許的 YouTube 音訊來源。")


def extract_audio_info(blob: bytes) -> tuple[str, str]:
    try:
        data = json.loads(blob)
        if not isinstance(data, dict):
            raise ValueError
        duration = data.get("duration")
        if (
            type(duration) not in (int, float)
            or "entries" in data
            or data.get("is_preview")
            or data.get("is_live")
            or data.get("fragments")
            or data.get("requested_formats")
            or not 0 < duration <= MAX_DURATION
            or data.get("live_status") not in (None, "not_live", "was_live")
            or data.get("availability") not in (None, "public")
            or (data.get("age_limit") or 0) >= 18
            or data.get("has_drm")
            or data.get("_type") not in (None, "video")
            or data.get("protocol") not in (None, "https")
            or data.get("vcodec") not in (None, "none")
            or data.get("acodec") in ("", "none")
        ):
            raise ValueError
        return google_audio_url(data.get("url")), str(data.get("title") or "YouTube")[:160]
    except (TypeError, ValueError):
        raise MediaError("只接受可公開播放、無需登入且最長 15 分鐘的單支影片。") from None


async def resolve_youtube(track: Track, media_file: Path) -> tuple[str, str, str, float]:
    if track.kind != "youtube" or not VIDEO_ID.fullmatch(track.value):
        raise MediaError("不支援的音訊來源。")
    bundled_deno = Path(sys.executable).parent / "deno"
    deno = str(bundled_deno) if bundled_deno.is_file() else shutil.which("deno")
    if not deno:
        raise MediaError("伺服器未設定 YouTube 所需的 Deno，請改用本機媒體。")
    blob = await subprocess_output(
        sys.executable,
        "-m",
        "yt_dlp",
        "--ignore-config",
        "--no-cache-dir",
        "--no-plugin-dirs",
        "--use-extractors",
        "Youtube",
        "--no-geo-bypass",
        "--proxy",
        "",
        "--js-runtimes",
        f"deno:{deno}",
        "--no-playlist",
        "--no-warnings",
        "--skip-download",
        "--dump-single-json",
        "--socket-timeout",
        "10",
        "--retries",
        "1",
        "--extractor-retries",
        "1",
        "--format",
        "bestaudio[protocol=https]",
        "--",
        f"https://www.youtube.com/watch?v={track.value}",
        timeout=30,
    )
    url, title = extract_audio_info(blob)

    info = json.loads(blob)
    if info.get("id") != track.value or info.get("extractor_key") != "Youtube":
        raise MediaError("invalid")
    options, duration = await download_public_audio(url, media_file, suffixes=(".googlevideo.com",))
    return str(media_file), title, options, duration
