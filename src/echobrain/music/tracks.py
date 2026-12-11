"""Validation and media primitives; no Discord login or third-party imports."""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass

VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
MEDIA_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
MEDIA_FORMATS = {
    ".wav": "wav",
    ".mp3": "mp3",
    ".flac": "flac",
    ".ogg": "ogg",
    ".opus": "ogg",
    ".m4a": "mov",
}
MAX_DURATION = 900
MAX_LOCAL_BYTES = 64 * 1024 * 1024
MAX_WAITING = 20


class MediaError(Exception):
    """Safe, user-facing explanation."""


@dataclass(frozen=True)
class Track:
    kind: str
    value: str
    title: str


async def _bounded(stream: asyncio.StreamReader, limit: int) -> bytes:
    data = bytearray()
    while chunk := await stream.read(65536):
        if len(data) + len(chunk) > limit:
            raise MediaError("invalid")
        data.extend(chunk)
    return bytes(data)


async def subprocess_output(
    *args: str, timeout: float, warning_check=None, limit: int = 8 * 1024 * 1024
) -> bytes:
    """Bound both pipes and reap on timeout, cancellation, or excessive metadata."""
    try:
        process = await asyncio.create_subprocess_exec(
            *args,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except OSError:
        raise MediaError("failed") from None
    readers = [
        asyncio.create_task(_bounded(process.stdout, limit)),
        asyncio.create_task(_bounded(process.stderr, 128 * 1024)),
    ]
    try:
        async with asyncio.timeout(timeout):
            stdout, stderr = await asyncio.gather(*readers)
            await process.wait()
    except (TimeoutError, asyncio.CancelledError, MediaError, OSError) as error:
        for task in readers:
            task.cancel()
        await asyncio.gather(*readers, return_exceptions=True)
        if process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
        await process.communicate()
        if isinstance(error, asyncio.CancelledError):
            raise
        raise MediaError("invalid") from None
    if process.returncode or (warning_check and not warning_check(stderr)):
        raise MediaError("invalid")
    return stdout
