"""Expose one local read-only operation. No caller-controlled argv or output strings."""

import json
import os
import shutil
from pathlib import Path

import nextcord as nc
from nextcord.ext import commands

from ..i18n import personal
from ..lifecycle import managed
from ..music.tracks import subprocess_output
from ..ui.forms import direct, is_owner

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

    @direct("dev")
    @managed
    async def dev(self, ix: nc.Interaction):
        await ix.response.defer(ephemeral=True)
        t = await personal(self.bot, ix)
        code = "denied"
        result = t(code)
        if is_owner(self.bot, ix):
            try:
                result = await status(self.bot.settings.workspace, t)
                code = "ok"
            except Exception:
                code = "failed"
                result = t(code)
        await self.bot.storage.db.execute(
            "INSERT INTO audit(operation,status) VALUES('worktree.show',?)", (code,)
        )
        await ix.edit_original_message(content=result[:500])
