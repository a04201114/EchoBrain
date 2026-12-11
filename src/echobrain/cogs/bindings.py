"""Runtime guards for guild binding subcommands. All responses stay private."""

from functools import wraps

import nextcord as nc

from ..i18n import personal
from ..lifecycle import managed
from ..ui.binding_views import BindingView


def owner(bot, ix):
    return (
        type(bot.settings.owner_id) is int
        and type(ix.user.id) is int
        and ix.user.id == bot.settings.owner_id
        and not getattr(ix.user, "bot", False)
    )


def manager(ix):
    permissions = getattr(ix.user, "guild_permissions", None)
    return all(
        getattr(p, "manage_guild", False) is True
        for p in (permissions, getattr(ix, "permissions", permissions))
    )


def guild_channel(ix, *, threads=False):
    ch = ix.channel
    return (
        ix.guild_id
        and ix.guild
        and ix.guild.id == ix.guild_id
        and getattr(ix.user, "guild", ix.guild).id == ix.guild_id
        and (isinstance(ch, nc.TextChannel) or (threads and isinstance(ch, nc.Thread)))
        and ch.guild.id == ix.guild_id
        and not getattr(ix.user, "bot", False)
    )


def binding_command(kind):
    def decorate(callback):
        @managed
        @wraps(callback)
        async def run(self, ix, action, *args, panel=None, persona_input=None):
            if panel is None:
                await ix.response.defer(ephemeral=True)
            t = await personal(self.bot, ix)

            async def reject(key):
                if panel is not None:
                    return await ix.response.send_message(t(key), ephemeral=True)
                return await ix.edit_original_message(content=t(key))

            if not guild_channel(ix, threads=kind == "ai"):
                return await reject("channel_required" if kind == "ai" else "text_required")
            bindings = self.bot.storage.bindings
            slot = ix.channel.id if kind == "ai" else 0
            async with bindings.controls[ix.guild_id, kind, slot]:
                if not (
                    (kind != "music" and owner(self.bot, ix)) or (kind != "orca" and manager(ix))
                ):
                    return await reject("denied" if kind == "orca" else "manager")
                before = bindings.get(ix.guild_id, kind, slot)
                if panel is not None:
                    if not panel.valid(ix) or (action != "refresh" and panel.route is not before):
                        return await reject("stale")
                    if not any(
                        i.custom_id.split(":")[2] == action and not i.disabled
                        for i in panel.children
                    ):
                        return await reject("denied")
                    if action == "persona" and persona_input is None:
                        if not self.can_configure(ix):
                            return await reject("denied")
                        return await ix.response.send_modal(panel.form())
                    try:
                        action, args = panel.update(ix, action, persona_input)
                    except (ValueError, KeyError, TypeError):
                        return await reject("invalid")
                try:
                    text = await callback(self, ix, t, action, *args)
                except Exception:
                    return await reject("failed")
                if action != "status" and panel is None:
                    return await ix.edit_original_message(content=text)
                route = bindings.get(ix.guild_id, kind, slot)
                issue = None
                if kind == "inbox" and not (self.private(ix.channel) and self.readable(ix)):
                    issue = "inbox_private"
                elif kind == "orca" and not self.private(ix):
                    issue = "orca_private"
                elif kind == "ai" and not self.can_configure(ix):
                    issue = "denied"
                elif kind == "ai" and not route and isinstance(ix.channel, nc.Thread):
                    workspace = await self.workspace_for((ix.guild_id, ix.channel.id))
                    if workspace and not workspace.archived:
                        issue = "personal_active"
                elif bindings.conflict(ix.guild_id, kind, slot, ix.channel.id):
                    issue = "binding_conflict"
                if issue:
                    text = t(issue)
                warning = bool(issue) or (action == "bind" and route is before)
                if kind == "ai" and route and route.model not in self.bot.settings.models:
                    warning = True
                    if not issue:
                        text = t("model_invalid", models=", ".join(self.bot.settings.models))
                view = BindingView(self, ix, t, kind, route, text, warning, blocked=bool(issue))
                if panel is not None:
                    panel.stop()
                    return await ix.response.edit_message(embed=view.embed, view=view)
                await ix.edit_original_message(embed=view.embed, view=view)

        return run

    return decorate
