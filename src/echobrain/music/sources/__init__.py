from pathlib import Path

from ..tracks import MEDIA_FORMATS, MEDIA_ID, VIDEO_ID, MediaError, Track
from .bilibili import bilibili_id, resolve_bilibili, valid_video_id
from .local import local_path, probe
from .youtube import resolve_youtube, youtube_id


def validate(kind: str, value: str) -> Track:
    if not isinstance(value, str) or not (
        kind == "local"
        and MEDIA_ID.fullmatch(value)
        or kind == "youtube"
        and VIDEO_ID.fullmatch(value)
        or kind == "bilibili"
        and valid_video_id(value)
    ):
        raise MediaError("invalid")
    return Track(kind, value, value)


def parse(raw: str, folder: Path) -> Track:
    if MEDIA_ID.fullmatch(raw):
        local_path(folder, raw)
        return validate("local", raw)
    try:
        return validate("youtube", youtube_id(raw))
    except MediaError:
        return validate("bilibili", bilibili_id(raw))


async def resolve(track: Track, folder: Path, temporary: Path):
    validate(track.kind, track.value)
    if track.kind == "local":
        path = local_path(folder, track.value)
        options, duration = await probe(path, MEDIA_FORMATS[path.suffix])
        return str(path.absolute()), track.title, options, duration
    if track.kind == "youtube":
        return await resolve_youtube(track, temporary)
    return await resolve_bilibili(track.value, temporary)
