from functools import partial

import nextcord as nc

from ..i18n import localized
from ..storage.direct import owner_dm


def direct(name, *, guild=False):
    contexts = [nc.InteractionContextType.bot_dm]
    if guild:
        contexts.append(nc.InteractionContextType.guild)
    return nc.slash_command(**localized(name), contexts=contexts)


def is_owner(bot, ix):
    return bool(
        bot.settings.owner_id
        and not getattr(ix.user, "bot", False)
        and ix.guild_id is None
        and (
            owner_dm(ix.channel, bot.settings.owner_id)
            or (
                isinstance(ix.channel, nc.PartialMessageable)
                and ix.channel.type == nc.ChannelType.private
                and ix.context == nc.InteractionContextType.bot_dm
            )
        )
        and ix.user.id == bot.settings.owner_id
    )


def button(view, action, label, callback, *, row=0, disabled=False, style=nc.ButtonStyle.secondary):
    item = nc.ui.Button(
        label=label,
        row=row,
        style=style,
        disabled=disabled,
        custom_id="eb:" + type(view).__name__ + ":" + action
        if view.timeout is None
        else nc.utils.MISSING,
    )
    item.callback = partial(callback, action)
    view.add_item(item)


def select(view, action, label, values, callback, *, row=1):
    item = nc.ui.StringSelect(
        placeholder=label,
        options=[nc.SelectOption(label=k, value=k) for k in values],
        row=row,
        custom_id="eb:" + type(view).__name__ + ":" + action
        if view.timeout is None
        else nc.utils.MISSING,
    )
    item.callback = partial(callback, action)
    view.add_item(item)


class Form(nc.ui.Modal):
    def __init__(self, title, submit, *fields):
        super().__init__(title, timeout=300)
        self.submit = submit
        for label, limit, default in fields:
            self.add_item(
                nc.ui.TextInput(
                    label,
                    max_length=limit,
                    default_value=default,
                    style=nc.TextInputStyle.paragraph if limit > 200 else nc.TextInputStyle.short,
                    required=True,
                )
            )

    async def callback(self, interaction):
        await self.submit(interaction, *(field.value.strip() for field in self.children))
