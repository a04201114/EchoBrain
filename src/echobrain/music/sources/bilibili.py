"""Narrow Bilibili adapter; offline FFmpeg input and bounded public downloads."""

from __future__ import annotations

import ipaddress
import json
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import aiohttp
from aiohttp.abc import AbstractResolver
from aiohttp.resolver import ThreadedResolver
from yarl import URL

from ..tracks import MAX_DURATION, MAX_LOCAL_BYTES, MediaError, subprocess_output

BV_ID = re.compile(r"BV[A-Za-z0-9]{10}")
AV_ID = re.compile(r"av[1-9][0-9]{0,17}")


def valid_video_id(video_id: str) -> bool:
    return bool(BV_ID.fullmatch(video_id) or AV_ID.fullmatch(video_id))


HOSTS = {"www.bilibili.com", "bilibili.com"}
CDN_SUFFIXES = (".bilivideo.com", ".bilivideo.cn")
CANONICAL = "https://www.bilibili.com/video/"


def bilibili_id(raw: str) -> str:
    if (
        not isinstance(raw, str)
        or len(raw) > 1000
        or not raw.isascii()
        or any(ord(c) <= 32 for c in raw)
    ):
        raise MediaError("請貼上單支 Bilibili 影片的 HTTPS BV 或 av 網址。")
    try:
        url = urlsplit(raw)
        item = url.path.removeprefix("/video/").removesuffix("/")
        if (
            url.scheme != "https"
            or url.netloc.lower() not in HOSTS
            or not url.path.startswith("/video/")
            or not valid_video_id(item)
            or "p" in parse_qs(url.query, keep_blank_values=True, max_num_fields=20)
        ):
            raise ValueError
    except ValueError:
        raise MediaError(
            "請貼上單支 Bilibili 影片的 HTTPS BV 或 av 網址，不支援分頁或短網址。"
        ) from None
    return item


def audio_url(raw: object) -> str:
    if (
        not isinstance(raw, str)
        or len(raw) > 8192
        or not raw.isascii()
        or any(ord(c) <= 32 for c in raw)
    ):
        raise MediaError("Bilibili 沒有提供允許的音訊來源。")
    try:
        url = urlsplit(raw)
        host = url.hostname
        if (
            url.scheme == "https"
            and host
            and url.netloc == host
            and host.endswith(CDN_SUFFIXES)
            and re.fullmatch(r"[a-z0-9.-]+", host)
            and not url.fragment
            and url.path.endswith((".m4s", ".m4a"))
        ):
            return raw
    except ValueError:
        pass
    raise MediaError("Bilibili 沒有提供允許的音訊來源。")


def extract_bilibili_info(blob: bytes, expected_id: str) -> tuple[object, str]:
    try:
        data = json.loads(blob)
        if not isinstance(data, dict):
            raise ValueError
        actual_id = data.get("id")
        id_matches = (
            actual_id == expected_id
            if BV_ID.fullmatch(expected_id)
            else (
                AV_ID.fullmatch(expected_id)
                and isinstance(actual_id, str)
                and BV_ID.fullmatch(actual_id)
                and data.get("original_url") == CANONICAL + expected_id
            )
        )
        duration = data.get("duration")
        if (
            data.get("extractor_key") != "BiliBili"
            or not id_matches
            or data.get("_type") not in (None, "video")
            or "entries" in data
            or not isinstance(duration, (float, int))
            or isinstance(duration, bool)
            or not 0 < duration <= MAX_DURATION
            or data.get("live_status") not in (None, "not_live", "was_live")
            or data.get("availability") not in (None, "public")
            or (data.get("age_limit") or 0) >= 18
            or data.get("has_drm")
            or data.get("is_preview")
            or data.get("is_live")
            or data.get("vcodec") != "none"
            or data.get("acodec") in (None, "", "none")
            or data.get("ext") != "m4a"
            or data.get("protocol") != "https"
            or data.get("requested_formats")
            or data.get("fragments")
        ):
            raise ValueError
        url = data.get("url")
        title = (
            str(data.get("title") or "Bilibili 音訊").replace("\n", " ").replace("\r", " ")[:160]
        )
        return url, title
    except (TypeError, ValueError):
        raise MediaError("Bilibili 只接受公開、無 DRM 且不超過 15 分鐘的單支影片。") from None


def extract_bilibili_audio(blob: bytes, expected_id: str) -> tuple[str, str]:
    raw, title = extract_bilibili_info(blob, expected_id)
    return audio_url(raw), title


def public_ip(raw: str) -> bool:
    try:
        ip = ipaddress.ip_address(raw)
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        return (
            ip.is_global
            and not ip.is_multicast
            and not ip.is_reserved
            and not getattr(ip, "is_site_local", False)
        )
    except ValueError:
        return False


class PublicCDNResolver(AbstractResolver):
    """aiohttp connects to these actual DNS results, with normal TLS verification."""

    def __init__(self, suffixes: tuple[str, ...]) -> None:
        self.suffixes = suffixes
        self.inner = ThreadedResolver()

    async def resolve(self, host, port=0, family=0):
        if not host.endswith(self.suffixes) or port != 443:
            raise OSError("Unexpected CDN endpoint")
        addresses = await self.inner.resolve(host, port, family)
        if not addresses or any(not public_ip(entry["host"]) for entry in addresses):
            raise OSError("Blocked non-public CDN address")
        return addresses

    async def close(self):
        await self.inner.close()


def permitted_metadata_warning(blob: bytes) -> bool:
    msg = blob.lower()
    return not any(
        word in msg
        for word in (
            b"supporter-only",
            b"preview will be extracted",
            b"requires login",
            b"login required",
            b"geo-restricted",
            b"not available in your region",
        )
    )


async def bilibili_metadata(canonical: str) -> bytes:
    return await subprocess_output(
        sys.executable,
        "-m",
        "yt_dlp",
        "--ignore-config",
        "--no-cache-dir",
        "--no-plugin-dirs",
        "--use-extractors",
        "BiliBili",
        "--no-geo-bypass",
        "--proxy",
        "",
        "--no-playlist",
        "--skip-download",
        "--dump-single-json",
        "--socket-timeout",
        "8",
        "--retries",
        "0",
        "--extractor-retries",
        "0",
        "--format",
        "bestaudio[ext=m4a][protocol=https]",
        "--",
        canonical,
        timeout=24,
        warning_check=permitted_metadata_warning,
    )


def select_bilibili_audio(blob: bytes, video_id: str) -> tuple[str, str]:
    raw, title = extract_bilibili_info(blob, video_id)
    try:
        return audio_url(raw), title
    except MediaError:
        pass
    formats = json.loads(blob).get("formats")
    if isinstance(formats, list):
        for fmt in reversed(formats):
            if (
                not isinstance(fmt, dict)
                or fmt.get("vcodec") != "none"
                or fmt.get("acodec") in (None, "", "none")
                or fmt.get("ext") != "m4a"
                or fmt.get("protocol") != "https"
                or fmt.get("has_drm")
                or fmt.get("is_preview")
                or fmt.get("fragments")
                or fmt.get("requested_formats")
            ):
                continue
            try:
                return audio_url(fmt.get("url")), title
            except MediaError:
                continue
    raise MediaError("Bilibili 沒有提供允許的音訊來源。")


async def resolve_bilibili(video_id: str, media_file: Path) -> tuple[str, str, str, float]:
    if not valid_video_id(video_id):
        raise MediaError("Bilibili 影片編號無效。")
    canonical = CANONICAL + video_id
    blob = await bilibili_metadata(canonical)
    url, title = select_bilibili_audio(blob, video_id)
    options, duration = await download_public_audio(
        url, media_file, suffixes=CDN_SUFFIXES, referer="https://www.bilibili.com/", demuxer="mov"
    )
    return str(media_file), title, options, duration


def audio_container(head: bytes) -> str:
    if len(head) >= 12 and head[4:8] == b"ftyp":
        return "mov"
    if head.startswith(bytes.fromhex("1a45dfa3")):
        return "matroska"
    raise MediaError("音訊不是支援的 MP4 或 WebM 格式。")


def complete_audio_length(status: int, length: int | None, content_range: str | None) -> int | None:
    if status not in (200, 206):
        raise MediaError(f"來源站沒有提供可直接播放的音軌（HTTP {status}）。")
    if length is not None and not 0 < length <= MAX_LOCAL_BYTES:
        raise MediaError("音訊無法直接下載，或超過 64 MiB 上限。")
    if status == 206 and (length is None or content_range != f"bytes 0-{length - 1}/{length}"):
        raise MediaError("來源站只提供部分音軌，未播放不完整檔案。")
    return length


async def download_public_audio(
    url: str,
    media_file: Path,
    *,
    suffixes: tuple[str, ...],
    referer: str | None = None,
    demuxer: str | None = None,
) -> tuple[str, float]:
    try:
        parts = urlsplit(url)
        if (
            not url.isascii()
            or len(url) > 8192
            or any(ord(c) <= 32 for c in url)
            or parts.scheme != "https"
            or parts.netloc != parts.hostname
            or not parts.hostname
            or not parts.hostname.endswith(suffixes)
            or not re.fullmatch(r"[a-z0-9.-]+", parts.hostname)
            or parts.fragment
        ):
            raise ValueError
    except ValueError:
        raise MediaError("音訊網址不在指定平台的允許範圍。") from None
    headers = {"Accept-Encoding": "identity", "Range": "bytes=0-"}
    if referer is not None:
        from yt_dlp.utils.networking import std_headers

        headers["Referer"] = referer
        headers["User-Agent"] = std_headers["User-Agent"]
    resolver = PublicCDNResolver(suffixes)
    try:
        connector = aiohttp.TCPConnector(resolver=resolver, use_dns_cache=False)
        timeout = aiohttp.ClientTimeout(total=45, connect=10, sock_read=12)
        async with aiohttp.ClientSession(
            connector=connector,
            timeout=timeout,
            trust_env=False,
            auto_decompress=False,
            cookie_jar=aiohttp.DummyCookieJar(),
        ) as session:
            async with session.get(
                URL(url, encoded=True), allow_redirects=False, headers=headers
            ) as response:
                length = complete_audio_length(
                    response.status, response.content_length, response.headers.get("Content-Range")
                )
                if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                    raise MediaError("音訊使用了不支援的傳輸編碼。")
                size = 0
                with media_file.open("xb") as handle:
                    async for chunk in response.content.iter_chunked(64 * 1024):
                        size += len(chunk)
                        if size > MAX_LOCAL_BYTES:
                            raise MediaError("音訊超過 64 MiB 上限。")
                        handle.write(chunk)
                if not size:
                    raise MediaError("音訊是空檔。")
                if length is not None and size != length:
                    raise MediaError("音軌未完整下載。")
    except (TimeoutError, aiohttp.ClientError, OSError):
        raise MediaError("音訊連線失敗或逾時。") from None
    finally:
        await resolver.close()
    with media_file.open("rb") as handle:
        detected = audio_container(handle.read(12))
    if demuxer is not None and detected != demuxer:
        raise MediaError("音訊容器不符合該平台預期格式。")
    from .local import probe

    return await probe(media_file, detected)
