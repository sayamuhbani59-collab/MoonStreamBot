"""Heartbeat fuer Multi-PC-Setup.

Jede MoonStream-Instanz schreibt alle 30 Sekunden in einen Status-Kanal
(Standard: #homectrl-status) eine Nachricht im Format:

    [hb] MoonStream@<machine_name> ts=<unix>

Der HomeCtrl-DashboardBot (fly.io) erkennt dieses Format und sortiert
den PC in die Online/Idle/Offline-Kategorie. So laeuft MoonStream
parallel zu HomectrlAgent auf dem gleichen Server.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Optional

import discord

from . import config

log = logging.getLogger("moonstream.hb")

INTERVAL_SEC = 30
ROLE_NAME = "MoonStream"


async def _finde_status_channel(client: discord.Client) -> Optional[discord.TextChannel]:
    gid = config.get_guild_id()
    if not gid:
        return None
    guild = client.get_guild(gid)
    if guild is None:
        return None

    # 1. Explizite ID in Config
    cid = config.get_heartbeat_channel_id()
    if cid:
        ch = guild.get_channel(cid)
        if isinstance(ch, discord.TextChannel):
            return ch

    # 2. Per Name (Standard: homectrl-status, dann moonstream-status)
    namen = (config.get_heartbeat_channel_name(), "homectrl-status", "moonstream-status")
    for name in namen:
        if not name:
            continue
        for ch in guild.text_channels:
            if ch.name == name:
                return ch
    return None


async def _einen_puls_senden(client: discord.Client) -> bool:
    ch = await _finde_status_channel(client)
    if ch is None:
        return False
    machine = config.get_machine_name()
    try:
        await ch.send(f"[hb] {ROLE_NAME}@{machine} ts={int(time.time())}")
        return True
    except discord.Forbidden:
        log.warning("Darf nicht in #%s posten (fehlende Rechte).", ch.name)
        return False
    except Exception as exc:
        log.warning("Heartbeat-Fehler: %s", exc)
        return False


async def heartbeat_loop(client: discord.Client) -> None:
    """Dauer-Task: alle 30s einen Heartbeat posten, solange der Bot laeuft."""
    await client.wait_until_ready()
    log.info("Heartbeat-Loop gestartet (%ss Intervall, machine=%s).",
             INTERVAL_SEC, config.get_machine_name())
    erst_erfolg = False
    while not client.is_closed():
        try:
            ok = await _einen_puls_senden(client)
            if ok and not erst_erfolg:
                log.info("Heartbeat erfolgreich gesendet (erster Puls).")
                erst_erfolg = True
            await asyncio.sleep(INTERVAL_SEC)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("Heartbeat-Loop Fehler: %s", exc)
            await asyncio.sleep(INTERVAL_SEC)
