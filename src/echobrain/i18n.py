import json
from functools import partial
from importlib.resources import files

import nextcord as nc

from .settings import LANGUAGES

TEXT = {
    loc: json.loads(files("echobrain.locales").joinpath(loc + ".json").read_text(encoding="utf-8"))
    for loc in LANGUAGES
}


def tr(loc, key, **fields):
    return TEXT[loc][key].format(**fields)


def translations(key):
    return {loc: tr(loc, key) for loc in LANGUAGES}


def localized(key, name=None):
    return dict(
        name=name or key,
        description=tr("en-US", key + "_desc"),
        name_localizations=translations(key),
        description_localizations=translations(key + "_desc"),
    )


def slash(key, name=None):
    return nc.slash_command(**localized(key, name), contexts=[nc.InteractionContextType.guild])


def option(key, values=(), **kwargs):
    if values:
        kwargs["choices"] = {tr("en-US", v): v for v in values}
        kwargs["choice_localizations"] = {tr("en-US", v): translations(v) for v in values}
    return nc.SlashOption(**localized(key), **kwargs)


async def personal(bot, ix):
    loc = await bot.storage.languages.get(ix.guild_id, ix.user.id, bot.settings.default)
    return partial(tr, loc)


def reason(error):
    key = str(error)
    return (
        key
        if key
        in {
            "invalid",
            "expired",
            "voice",
            "music_restricted",
            "join",
            "playlist_limit",
            "capacity",
            "missing",
            "manager",
            "nothing",
            "no_previous",
            "list_name",
        }
        else "invalid"
    )
