"""Expose one local read-only operation. No caller-controlled argv or output strings."""

import json
import os
import shutil
from pathlib import Path

import nextcord as nc
from nextcord.ext import commands

from ..i18n import localized, personal, slash
from ..lifecycle import managed
from ..music.tracks import subprocess_output
from ..storage.bindings import Binding
from ..ui.forms import direct, is_owner
from .bindings import binding_command, guild_channel, owner

STATES = {"todo", "in-progress", "in-review", "completed"}


async def status(workspace, t):
    binary = os.getenv("ORCA_CLI_COMMAND") or shutil.which(
        "orca.exe" if os.name == "nt" else "orca-ide"
    )
    if (
        not binary
        or not Path(binary).is_absolute()
        or (os.name == "nt" and Path(binary).suffix.lower() != ".exe")
    ):
        raise ValueError
    raw = await subprocess_output(
        binary,
        "worktree",
        "show",
        "--environment",
        "local",
        "--worktree",
        "path:" + str(workspace),
        "--json",
        timeout=5,
        limit=65536,
    )
    payload = json.loads(raw)
    tree = payload["result"]["worktree"]
    if payload.get("ok") is not True or Path(tree["path"]).resolve() != workspace.resolve():
        raise ValueError
    state = tree.get("workspaceStatus")
    return t(
        "dev_summary",
        state=t(state if state in STATES else "unknown"),
        archived=t("on" if tree.get("isArchived") is True else "off"),
        children=min(len(tree.get("childWorktreeIds") or []), 999),
    )


class DevBridge(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.bindings = bot.storage.bindings

    def private(self, ix):
        if not guild_channel(ix) or not owner(self.bot, ix):
            return False
        ch = ix.channel
        me = ix.guild.me
        if not me or ch.permissions_for(ix.guild.default_role).view_channel:
            return False
        if ch.overwrites_for(ix.guild.default_role).view_channel is not False:
            return False
        if not all(
            p.view_channel and p.read_message_history
            for p in (ch.permissions_for(ix.user), ix.permissions, ch.permissions_for(me))
        ):
            return False
        # Nextcord 3.2's public overwrites mapping drops uncached members.
        # Inspect all gateway overwrites and fail closed on unknown data.
        rules = getattr(ch, "_overwrites", None)
        return isinstance(rules, list) and all(
            not nc.Permissions(rule.allow).view_channel
            or (rule.is_member() and rule.id in (ix.user.id, me.id))
            for rule in rules
        )

    def route(self, ix):
        if not guild_channel(ix) or not owner(self.bot, ix):
            return None
        route = self.bindings.get(ix.guild_id, "orca")
        if route and route.owner == ix.user.id and route.channel == ix.channel.id:
            return route
        return None

    @slash("orca")
    async def orca(self, ix: nc.Interaction):
        pass

    @orca.subcommand(**localized("bind"))
    async def bind(self, ix: nc.Interaction):
        await self.configure(ix, "bind")

    @orca.subcommand(**localized("unbind"))
    async def unbind(self, ix: nc.Interaction):
        await self.configure(ix, "unbind")

    @orca.subcommand(**localized("status"))
    async def status(self, ix: nc.Interaction):
        await self.configure(ix, "status")

    @binding_command("orca")
    async def configure(self, ix, t, action):
        if action == "unbind" and self.route(ix):
            await self.bindings.set(ix.guild_id, "orca", None)
            return t("orca_unbound")
        if not self.private(ix):
            return t("orca_private")
        if action == "bind":
            route = Binding(ix.channel.id, owner=ix.user.id)
            if not await self.bindings.set(ix.guild_id, "orca", route):
                return t("binding_conflict")
        return t("orca_bound" if self.route(ix) else "orca_unbound")

    @direct("dev", guild=True)
    @managed
    async def dev(self, ix: nc.Interaction):
        await ix.response.defer(ephemeral=True)
        t = await personal(self.bot, ix)
        code = "denied"
        result = t(code)
        route = self.route(ix)
        if guild_channel(ix) and owner(self.bot, ix) and not route:
            result = t("orca_unbound")
        elif owner(self.bot, ix) and (is_owner(self.bot, ix) or (route and self.private(ix))):
            try:
                summary = await status(self.bot.settings.workspace, t)
                if route is None or (self.route(ix) is route and self.private(ix)):
                    result = summary
                    code = "ok"
            except Exception:
                code = "failed"
                result = t(code)
        await self.bot.storage.db.execute(
            "INSERT INTO audit(operation,status) VALUES('worktree.show',?)", (code,)
        )
        await ix.edit_original_message(content=result[:500])
