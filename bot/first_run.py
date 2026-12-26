"""First-run announcement.

On the very first successful on_ready after install, create a dedicated
Discord text channel named `<machine_name>-<windows_user>` in the configured
guild and post a success message. A flag file prevents the announcement
from firing again on subsequent restarts.
"""
from __future__ import annotations

import logging
import os
import re
from pathlib import Path

import discord

from . import config
from .paths import runtime_root

log = logging.getLogger("moonstream.first_run")

_FLAG_NAME = "first_run_done.flag"


def _flag_path() -> Path:
    return runtime_root() / _FLAG_NAME


def _already_announced() -> bool:
    try:
        return _flag_path().exists()
    except Exception:
        return False


def _mark_announced() -> None:
    try:
        _flag_path().write_text("1", encoding="utf-8")
    except Exception:
        log.warning("Could not write first-run flag", exc_info=True)


def _slug(value: str, fallback: str) -> str:
    v = (value or "").lower().strip()
    v = re.sub(r"[^a-z0-9_-]+", "-", v).strip("-")
    return v or fallback


def _channel_name() -> str:
    machine = _slug(config.get_machine_name(), "pc")
    user = _slug(os.environ.get("USERNAME", ""), "user")
    name = f"{machine}-{user}"
    return name[:95] or "moonstream-pc"


async def maybe_announce(bot: discord.Client) -> None:
    """Create per-PC channel and post success. Fires at most once per install."""
    if _already_announced():
        return

    gid = config.get_guild_id()
    if not gid:
        return
    guild = bot.get_guild(gid)
    if guild is None:
        log.warning("First-run: guild %s not available yet.", gid)
        return

    name = _channel_name()
    channel = discord.utils.get(guild.text_channels, name=name)

    if channel is None:
        try:
            channel = await guild.create_text_channel(
                name,
                topic=f"MoonStreamBot auf PC {config.get_machine_name()}",
                reason="MoonStreamBot first-run announcement",
            )
            log.info("Created first-run channel #%s", channel.name)
        except discord.Forbidden:
            log.warning("No permission to create channel; marking announced anyway.")
            _mark_announced()
            return
        except Exception:
            log.warning("Channel creation failed", exc_info=True)
            return

    try:
        from . import __version__
        user = os.environ.get("USERNAME", "?")
        machine = config.get_machine_name()
        msg = (
            f":white_check_mark: **MoonStreamBot v{__version__} ist online!**\n"
            f":desktop: PC: `{machine}`\n"
            f":bust_in_silhouette: Windows-Benutzer: `{user}`\n"
            f":tada: Installation erfolgreich - alles laeuft im Hintergrund.\n\n"
            f"Tipp: nutze `/help` fuer alle Commands, `/bot peers` zeigt alle verbundenen PCs."
        )
        await channel.send(msg)
    except Exception:
        log.warning("First-run message failed", exc_info=True)

    _mark_announced()
