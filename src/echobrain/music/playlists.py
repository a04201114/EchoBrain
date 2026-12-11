"""Small guild-scoped saved playlists, containing validated IDs only."""

import json
import unicodedata

from .tracks import MAX_WAITING, MediaError, Track

MAX_LISTS = 12
MAX_STORE_BYTES = 96_000


def clean_name(name: str) -> str:
    name = unicodedata.normalize("NFC", name.strip())
    if not 1 <= len(name) <= 32 or any(unicodedata.category(ch).startswith("C") for ch in name):
        raise MediaError("list_name")
    return name


def encode(tracks: tuple[Track, ...]) -> bytes:
    from .sources import validate

    if not 0 < len(tracks) <= MAX_WAITING:
        raise MediaError("capacity")
    rows = []
    for t in tracks:
        validate(t.kind, t.value)
        rows.append({"kind": t.kind, "value": t.value})
    return json.dumps(rows).encode()


def decode(blob: bytes) -> tuple[Track, ...]:
    from .sources import validate

    try:
        if not isinstance(blob, bytes) or len(blob) > MAX_STORE_BYTES:
            raise ValueError
        entries = json.loads(blob)
        if (
            not isinstance(entries, list)
            or not 0 < len(entries) <= MAX_WAITING
            or any(not isinstance(e, dict) or set(e) != {"kind", "value"} for e in entries)
        ):
            raise ValueError
        return tuple(validate(e["kind"], e["value"]) for e in entries)
    except (ValueError, TypeError, RecursionError):
        raise MediaError("invalid") from None
