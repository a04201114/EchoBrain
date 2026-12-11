from functools import partial
from math import ceil
from time import time

import nextcord as nc

from ..i18n import tr

INFO = 0x5865F2
PLAYING = SUCCESS = 0x3BA55D
PAUSED = WARN = 0xFAA61A
ERROR = 0xED4245
IDLE = DONE = 0x4F545C
BRAND = 0x7C5CFF
STATUS = {
    "playing": ("▶️", PLAYING),
    "loading": ("⏳", BRAND),
    "paused": ("⏸️", PAUSED),
    "error": ("⚠️", ERROR),
    "idle": ("💤", IDLE),
}


def truncate(text, n):
    if n < 1:
        return ""
    return text if len(text) <= n else text[: n - 1] + "…"


def display(text, n=100):
    return truncate(nc.utils.escape_markdown(nc.utils.escape_mentions(" ".join(text.split()))), n)


def progress(elapsed, duration):
    position = max(0, min(15, int(15 * elapsed / duration))) if duration else 0
    return "━" * position + "●" + "─" * (15 - position)


def clock(seconds):
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def panel_embed(player, locale):
    t = partial(tr, locale)
    s = player.state.snapshot()
    if player.error:
        key = "error"
    elif not s.current:
        key = "idle"
    elif s.loading:
        key = "loading"
    else:
        key = "paused" if s.paused else "playing"
    icon, color = STATUS[key]
    title = display(s.current.track.title, 160) if s.current else t("hint")
    lines = [title]
    if s.duration:
        end = ceil(time() + s.duration - s.elapsed)
        eta = "" if s.paused else f"  <t:{end}:R>"
        lines.append(
            f"`{clock(s.elapsed)} {progress(s.elapsed, s.duration)} {clock(s.duration)}`{eta}"
        )
    embed = nc.Embed(title=f"{icon} {t(key)}", description="\n\n".join(lines), color=color)
    embed.set_footer(
        text=f"EchoBrain  •  {t('queue')} {len(s.waiting)}  •  {t('repeat')} {t(s.repeat)}  •  {t('shuffle')} {t('on' if s.shuffle else 'off')}  •  🔊 {player.volume}%"
    )
    return embed
