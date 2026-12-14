import json
import os
from pathlib import Path

from ..tracks import (
    MAX_DURATION,
    MAX_LOCAL_BYTES,
    MEDIA_FORMATS,
    MEDIA_ID,
    MediaError,
    subprocess_output,
)


def _reserved(name: str) -> bool:
    if os.name != "nt":
        return False
    if hasattr(os.path, "isreserved"):
        return os.path.isreserved(name)
    return Path(name).is_reserved()  # Python 3.12


def local_path(base: Path, name: str) -> Path:
    if not MEDIA_ID.fullmatch(name) or base.is_symlink() or base.is_junction() or _reserved(name):
        raise MediaError("請輸入媒體名稱（不含副檔名），或允許的 YouTube 連結。")
    matches = [
        path
        for suffix in MEDIA_FORMATS
        if (path := base / (name + suffix)).is_file()
        and not path.is_symlink()
        and path.stat().st_nlink == 1
    ]
    if len(matches) != 1:
        raise MediaError("找不到唯一對應的媒體檔，可先試 `/play demo`。")
    if not (0 < matches[0].stat().st_size <= MAX_LOCAL_BYTES):
        raise MediaError("媒體檔須小於或等於 64 MiB，且不能是空檔。")
    return matches[0]


async def probe(path: Path, demuxer: str) -> tuple[str, float]:
    try:
        probe = await subprocess_output(
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "file,pipe",
            "-f",
            demuxer,
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=codec_type:format=duration",
            "-of",
            "json",
            str(path),
            timeout=8,
        )
        info = json.loads(probe)
        if not info.get("streams") or not 0 < float(info["format"]["duration"]) <= MAX_DURATION:
            raise ValueError
    except (AttributeError, TypeError, ValueError, KeyError):
        raise MediaError("媒體須有音軌，且長度不超過 15 分鐘。") from None
    return f"-nostdin -protocol_whitelist file,pipe -f {demuxer}", float(info["format"]["duration"])


def make_demo(path: Path) -> None:
    """Generate an original 8-second diagnostic tune, without downloading content."""
    import math
    import struct
    import wave

    rate = 16000
    notes = (261.626, 329.628, 392.0, 523.251, 440, 392, 329.628, 261.626)
    with wave.open(str(path) if isinstance(path, Path) else path, "wb") as audio:
        audio.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        for hz in notes:
            pcm = bytearray()
            for i in range(rate):
                t = i / rate
                gain = min(t * 20, (1 - t) * 4, 1)
                sample = math.sin(math.tau * hz * t) + 0.15 * math.sin(math.tau * hz * 2 * t)
                pcm.extend(struct.pack("<h", int(4000 * gain * sample)))
            audio.writeframes(pcm)
