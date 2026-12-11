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


def component_id(view, module, action):
    suffix = "" if view.timeout is None else ":" + view.id
    return f"eb:{module}:{action}{suffix}"


def button(
    view,
    action,
    label,
    callback,
    *,
    module,
    emoji=None,
    row=0,
    disabled=False,
    style=nc.ButtonStyle.secondary,
):
    item = nc.ui.Button(
        label=label,
        emoji=emoji,
        row=row,
        style=style,
        disabled=disabled,
        custom_id=component_id(view, module, action),
    )
    item.callback = partial(callback, action)
    view.add_item(item)


def select(view, action, label, values, callback, *, module, row=1, current=None, disabled=False):
    item = nc.ui.StringSelect(
        placeholder=label,
        disabled=disabled,
        options=[nc.SelectOption(label=k, value=k, default=k == current) for k in values],
        row=row,
        custom_id=component_id(view, module, action),
    )
    item.callback = partial(callback, action)
    view.add_item(item)


class Form(nc.ui.Modal):
    def __init__(self, title, submit, *fields, module, action, required=True):
        super().__init__(title, timeout=300)
        self.custom_id = component_id(self, module, action)
        self.submit = submit
        for i, (label, limit, default) in enumerate(fields):
            self.add_item(
                nc.ui.TextInput(
                    label,
                    max_length=limit,
                    default_value=default,
                    style=nc.TextInputStyle.paragraph if limit > 200 else nc.TextInputStyle.short,
                    custom_id=component_id(self, module, f"field{i}"),
                    required=required,
                )
            )

    async def callback(self, interaction):
        if self.is_finished() or interaction.is_expired():
            return
        self.stop()
        await self.submit(interaction, *((field.value or "").strip() for field in self.children))
