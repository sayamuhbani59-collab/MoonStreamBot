"""MoonStreamBot - Haupt-Discord-Bot (v1.1).

Modi:
  MoonStreamBot                  - normaler Start
  MoonStreamBot --setup          - Token/Server/Kanal/Update-Repo eintragen
  MoonStreamBot --info           - zeigt was konfiguriert ist
  MoonStreamBot --reset          - loescht die gespeicherte Konfig
  MoonStreamBot --update         - einmaliger Update-Check + Install
"""
from __future__ import annotations

import asyncio
import datetime as _dt
import getpass
import logging
import re
import sys
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands

from . import (
    __version__,
    apps as apps_mod,
    aufnahme,
    autostart,
    clipboard_mod,
    config,
    datei as datei_mod,
    dienst,
    eingabe,
    first_run,
    heartbeat,
    monitoring,
    moonlight_client,
    moonlight_mod,
    pc_control,
    prozess,
    standort,
    streams,
    sysinfo,
    system_erweitert,
    tailscale as tailscale_mod,
    toast,
    updater,
)
from .paths import runtime_root

log = logging.getLogger("moonstream")


# -----------------------------------------------------------------------------
# Setup-Konsole
# -----------------------------------------------------------------------------
def _ask(prompt: str, secret: bool = False, allow_empty: bool = False) -> str:
    while True:
        try:
            value = getpass.getpass(prompt) if secret else input(prompt)
        except EOFError:
            value = ""
        value = value.strip()
        if value or allow_empty:
            return value
        print("  Bitte etwas eingeben.")


def _looks_like_token(t: str) -> bool:
    return bool(re.match(r"^[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{20,}$", t))


def run_setup() -> int:
    print()
    print(f"  === MoonStreamBot v{__version__} - Einrichtung ===")
    print()
    print("  Der Bot-Token wird MIT DPAPI VERSCHLUESSELT auf diesem PC gespeichert.")
    print("  Nur dein Windows-Benutzer auf diesem PC kann ihn entschluesseln.")
    print()
    bestehender = config.get_token()
    if bestehender:
        print(f"  Bereits gespeichert: Token (endet auf ...{bestehender[-6:]})")
        wahl = _ask("  Neuen Token eintragen? (j/N): ", allow_empty=True).lower()
        if wahl not in {"j", "ja", "y", "yes"}:
            token = bestehender
        else:
            token = _ask("  Discord Bot-Token: ", secret=True)
    else:
        token = _ask("  Discord Bot-Token: ", secret=True)

    if not _looks_like_token(token):
        print("  WARNUNG: Der Token sieht nicht wie ein Discord-Bot-Token aus.")
        w = _ask("  Trotzdem speichern? (j/N): ", allow_empty=True).lower()
        if w not in {"j", "ja", "y", "yes"}:
            print("  Abgebrochen.")
            return 1

    guild_default = config.get_guild_id() or ""
    g = _ask(f"  Discord-Server-ID [{guild_default}]: ", allow_empty=True) or (str(guild_default) if guild_default else "")
    if not g.isdigit():
        print("  Server-ID muss eine Zahl sein. Abgebrochen.")
        return 1

    channel_default = config.get_channel_id()
    c = _ask(f"  Discord-Kanal-ID (leer = Bot entscheidet) [{channel_default or ''}]: ", allow_empty=True)
    if not c:
        channel_id = channel_default
    elif c.isdigit():
        channel_id = int(c)
    else:
        print("  Kanal-ID muss eine Zahl oder leer sein.")
        return 1

    repo_default = config.get_update_repo() or ""
    repo = _ask(f"  GitHub-Repo fuer Auto-Update (owner/name) [{repo_default}]: ", allow_empty=True) or repo_default
    if repo and not re.match(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$", repo):
        print("  WARNUNG: Format sollte 'owner/name' sein. Wird trotzdem gespeichert.")

    try:
        config.set_token(token)
        config.set_guild_id(int(g))
        config.set_channel_id(channel_id)
        config.set_update_repo(repo or None)
    except Exception as exc:
        print(f"  FEHLER beim Speichern: {exc}")
        return 1

    print()
    print(f"  Fertig. Konfig liegt in: {runtime_root()}")
    print("  Starte den Bot jetzt ohne --setup.")
    return 0


def run_info() -> int:
    tok = config.get_token()
    print()
    print(f"  MoonStreamBot v{__version__} - gespeicherte Konfiguration")
    print(f"  Daten-Ordner : {runtime_root()}")
    print(f"  Token        : {'(gesetzt, endet auf ...' + tok[-6:] + ')' if tok else '(noch nicht eingetragen)'}")
    print(f"  Server-ID    : {config.get_guild_id() or '(nicht gesetzt)'}")
    print(f"  Kanal-ID     : {config.get_channel_id() or '(automatisch)'}")
    print(f"  Update-Repo  : {config.get_update_repo() or '(leer - kein Auto-Update)'}")
    print(f"  Update-Check : alle {config.get_update_check_minuten()} min, Auto-Install: {'an' if config.get_update_auto_install() else 'aus'}")
    print(f"  Update-Kanal : {config.get_update_kanal() or '(Standard-Kanal)'}")
    return 0


def run_reset() -> int:
    from .config import _config_path  # type: ignore[attr-defined]

    p = _config_path()
    if p.exists():
        p.unlink()
        print(f"  Konfig geloescht: {p}")
    else:
        print("  Keine Konfig vorhanden.")
    return 0


def run_update_check() -> int:
    repo = config.get_update_repo()
    if not repo:
        print("  Kein Update-Repo gesetzt. Mit --setup eintragen.")
        return 1
    print(f"  Pruefe {repo} ...")
    ok, msg = updater.auto_update_versuchen()
    print(f"  {msg}")
    return 0 if ok or "Keine neuere" in msg else 2


# -----------------------------------------------------------------------------
# Discord-Bot
# -----------------------------------------------------------------------------
INTENTS = discord.Intents.default()
INTENTS.message_content = False


class MoonStreamBot(commands.Bot):
    def __init__(self) -> None:
        super().__init__(command_prefix="!unused!", intents=INTENTS)
        self.guild_obj: discord.Object | None = None
        self.alarm_task: asyncio.Task | None = None
        self.update_task: asyncio.Task | None = None
        self.heartbeat_task: asyncio.Task | None = None

    async def setup_hook(self) -> None:
        gid = config.get_guild_id()
        if gid:
            self.guild_obj = discord.Object(id=gid)
            self.tree.copy_global_to(guild=self.guild_obj)
            synced = await self.tree.sync(guild=self.guild_obj)
            log.info(
                "Slash-Commands synchronisiert: %d (Guild %d) machine=%s",
                len(synced), gid, config.get_machine_name(),
            )
        # Hintergrundaufgaben
        self.alarm_task = asyncio.create_task(monitoring.alarm_loop(self))
        self.update_task = asyncio.create_task(_update_loop(self))
        if config.get_heartbeat_enabled():
            self.heartbeat_task = asyncio.create_task(heartbeat.heartbeat_loop(self))


bot = MoonStreamBot()


async def _nur_in_guild(ia: discord.Interaction) -> bool:
    gid = config.get_guild_id()
    if gid and ia.guild_id != gid:
        await ia.response.send_message("Only works in the configured server.", ephemeral=True)
        return False
    # Multi-PC: if a command channel is bound, this bot only listens there.
    cc = config.get_command_channel_id()
    if cc and ia.channel_id != cc:
        machine = config.get_machine_name()
        await ia.response.send_message(
            f"This bot ({machine}) only listens in <#{cc}>.",
            ephemeral=True,
        )
        return False
    return True


async def _nur_admin(ia: discord.Interaction) -> bool:
    if not await _nur_in_guild(ia):
        return False
    perms = getattr(ia.user, "guild_permissions", None)
    if perms is None or not (perms.administrator or perms.manage_guild):
        await ia.response.send_message(
            "Admin only (need Administrator or Manage-Server permission).",
            ephemeral=True,
        )
        return False
    return True


def _codeblock(text: str, lang: str = "") -> str:
    if len(text) > 1900:
        text = text[:1900] + "\n..."
    return f"```{lang}\n{text}\n```"


# ------------------------------- /stream -------------------------------------
stream_group = app_commands.Group(name="stream", description="Browser stream via Cloudflare")


@stream_group.command(name="start", description="Start the browser stream and post the link.")
async def stream_start(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await ia.response.defer(thinking=True)
    if streams.is_running():
        await ia.followup.send("Stream already running. Use **/stream status** for the link.")
        return

    def _starten_und_lesen() -> tuple[str | None, str]:
        streams.start_stream()
        return streams.read_current_link(timeout=150.0)

    link, voller_text = await asyncio.to_thread(_starten_und_lesen)
    if link:
        pw = ""
        for line in voller_text.splitlines():
            s = line.strip()
            if s.lower().startswith("passwort:") or s.lower().startswith("password:"):
                pw = s.split(":", 1)[1].strip()
        parts = [f"**Stream live.** Link: <{link}>"]
        if pw and pw.lower() not in {"kein passwort.", "no password.", ""}:
            parts.append(f"Password: `{pw}`")
        await ia.followup.send("\n".join(parts))
    else:
        await ia.followup.send(
            "Stream started, but no link after 150 s. Try **/stream status** again shortly."
        )


@stream_group.command(name="stop", description="Stop the browser stream.")
async def stream_stop(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await ia.response.defer(thinking=True)
    await asyncio.to_thread(streams.stop_stream)
    await ia.followup.send("Stream stopped.")


@stream_group.command(name="status", description="Show stream link and status.")
async def stream_status(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    laeuft = await asyncio.to_thread(streams.is_running)
    txt = await asyncio.to_thread(streams.status_text)
    status = "running" if laeuft else "off"
    await ia.response.send_message(f"**Stream:** {status}\n{_codeblock(txt)}", ephemeral=True)


fern_group = app_commands.Group(
    name="remote",
    description="Mouse/keyboard passthrough on the browser stream",
    parent=stream_group,
)


@fern_group.command(name="on", description="Turn remote control on.")
async def fern_an(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await asyncio.to_thread(streams.start_remote_control)
    await ia.response.send_message("Remote control: on.", ephemeral=True)


@fern_group.command(name="off", description="Turn remote control off.")
async def fern_aus(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await asyncio.to_thread(streams.stop_remote_control)
    await ia.response.send_message("Remote control: off.", ephemeral=True)


# ------------------------------ /moonlight -----------------------------------
ml_group = app_commands.Group(name="moonlight", description="Moonlight / Sunshine game streaming")


@ml_group.command(name="start", description="Start the Sunshine host service.")
async def ml_sun_start(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    if not moonlight_mod.sunshine_installed():
        await ia.response.send_message(
            "Sunshine not installed. Use **/moonlight host** to get the setup.", ephemeral=True
        )
        return
    if moonlight_mod.sunshine_running():
        await ia.response.send_message("Sunshine already running.", ephemeral=True)
        return
    ok = await asyncio.to_thread(moonlight_mod.sunshine_start)
    await ia.response.send_message("Sunshine started." if ok else "Could not start Sunshine.")


@ml_group.command(name="stop", description="Stop Sunshine.")
async def ml_sun_stop(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    ok = await asyncio.to_thread(moonlight_mod.sunshine_stop)
    await ia.response.send_message("Sunshine stopped." if ok else "Sunshine was not running.")


@ml_group.command(name="status", description="Sunshine status.")
async def ml_sun_status(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    inst = moonlight_mod.sunshine_installed()
    laeuft = moonlight_mod.sunshine_running()
    await ia.response.send_message(
        f"Sunshine installed: {'yes' if inst else 'no'} - running: {'yes' if laeuft else 'no'}",
        ephemeral=True,
    )


@ml_group.command(name="host", description="Send the Host-PC setup ZIP in chat.")
async def ml_host_paket(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    p = moonlight_mod.host_zip()
    if not p.exists():
        await ia.response.send_message("Host-PC-Setup.zip missing from the EXE.", ephemeral=True)
        return
    await ia.response.send_message(
        "Host-PC-Setup.zip - unzip on the host PC and run Setup.bat.",
        file=discord.File(str(p)),
        ephemeral=True,
    )


@ml_group.command(name="client", description="Send the Client-PC setup ZIP in chat.")
async def ml_steuer_paket(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    p = moonlight_mod.steuer_zip()
    if not p.exists():
        await ia.response.send_message("Client-PC-Setup.zip missing from the EXE.", ephemeral=True)
        return
    await ia.response.send_message(
        "Client-PC-Setup.zip - unzip and run Setup.bat.",
        file=discord.File(str(p)),
        ephemeral=True,
    )


# ---- Moonlight client (this PC controls others) ----
@ml_group.command(name="setup", description="Install Moonlight-Qt on this PC (download + unzip).")
async def ml_setup(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    if moonlight_client.is_installed():
        exe = moonlight_client.find_moonlight_exe()
        await ia.response.send_message(f"Moonlight already installed: `{exe}`", ephemeral=True)
        return
    await ia.response.defer(thinking=True, ephemeral=True)
    try:
        exe = await asyncio.to_thread(moonlight_client.install_portable)
    except Exception as exc:
        await ia.followup.send(f"Install failed: {exc}", ephemeral=True)
        return
    await ia.followup.send(f"Moonlight installed: `{exe}`", ephemeral=True)


@ml_group.command(name="hosts", description="List hosts this PC is paired with.")
async def ml_hosts(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    liste = await asyncio.to_thread(moonlight_client.list_paired_hosts)
    if not liste:
        await ia.response.send_message(
            "No paired hosts yet. Use `/moonlight pair host:<name>`.", ephemeral=True
        )
        return
    lines = []
    for h in liste:
        ip = h["remote_ip"] or h["local_ip"] or "?"
        lines.append(f"- **{h['name']}**  ({ip})")
    await ia.response.send_message("\n".join(lines), ephemeral=True)


@ml_group.command(name="pair", description="Pair with a host (shows the PIN to enter on it).")
@app_commands.describe(host="Hostname or IP (Tailscale IP works too)")
async def ml_pair(ia: discord.Interaction, host: str) -> None:
    if not await _nur_admin(ia):
        return
    if not moonlight_client.is_installed():
        await ia.response.send_message(
            "Install Moonlight first: `/moonlight setup`", ephemeral=True
        )
        return
    await ia.response.defer(thinking=True, ephemeral=True)
    ok, pin, msg = await asyncio.to_thread(moonlight_client.pair, host)
    if not ok:
        await ia.followup.send(f"Pairing failed: {msg}", ephemeral=True)
        return
    await ia.followup.send(
        f"**PIN: `{pin}`**\n"
        f"Open the host's Sunshine web UI (https://{host}:47990) within 60 s "
        f"and enter this PIN. Then use `/moonlight connect host:{host}`.",
        ephemeral=True,
    )


@ml_group.command(name="connect", description="Open Moonlight on this PC and stream the host.")
@app_commands.describe(host="Hostname or IP", app="App to stream (default: Desktop)")
async def ml_connect(ia: discord.Interaction, host: str, app: str = "Desktop") -> None:
    if not await _nur_admin(ia):
        return
    if not moonlight_client.is_installed():
        await ia.response.send_message(
            "Install Moonlight first: `/moonlight setup`", ephemeral=True
        )
        return
    ok, msg = await asyncio.to_thread(moonlight_client.start_stream, host, app)
    await ia.response.send_message(msg, ephemeral=True)


@ml_group.command(name="disconnect", description="Close any running Moonlight stream on this PC.")
async def ml_disconnect(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    killed = await asyncio.to_thread(moonlight_client.stop_stream)
    await ia.response.send_message(
        f"Closed {killed} Moonlight window(s)." if killed else "Moonlight was not running.",
        ephemeral=True,
    )


# ------------------------------ /tailscale -----------------------------------
tail_group = app_commands.Group(name="tailscale", description="Tailscale VPN (connect PCs across networks)")


@tail_group.command(name="status", description="Show Tailscale status on this PC.")
async def ts_status(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    if not tailscale_mod.is_installed():
        await ia.response.send_message(
            "Tailscale not installed. Use `/tailscale setup` to get the installer.",
            ephemeral=True,
        )
        return
    s = await asyncio.to_thread(tailscale_mod.status)
    if not s:
        await ia.response.send_message(
            "Tailscale is installed but not logged in. Open the Tailscale tray icon and sign in.",
            ephemeral=True,
        )
        return
    ip = tailscale_mod.my_ip() or "?"
    self_info = s.get("Self", {})
    name = (self_info.get("HostName") or "?")
    online = "online" if self_info.get("Online") else "offline"
    peer_count = len(s.get("Peer") or {})
    await ia.response.send_message(
        f"**{name}** - {online}\nTailscale IP: `{ip}`\nPeers: {peer_count}",
        ephemeral=True,
    )


@tail_group.command(name="ip", description="Show this PC's Tailscale IP.")
async def ts_ip(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    ip = await asyncio.to_thread(tailscale_mod.my_ip)
    if not ip:
        await ia.response.send_message("No Tailscale IP (not installed or not logged in).", ephemeral=True)
        return
    await ia.response.send_message(f"`{ip}`", ephemeral=True)


@tail_group.command(name="peers", description="List other devices on your tailnet.")
async def ts_peers(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    liste = await asyncio.to_thread(tailscale_mod.peers)
    if not liste:
        await ia.response.send_message("No peers (install/login missing, or no other devices).", ephemeral=True)
        return
    lines = []
    for p in liste:
        icon = "🟢" if p["online"] else "⚫"
        lines.append(f"{icon} **{p['host']}**  `{p['ip']}`  ({p['os']})")
    await ia.response.send_message("\n".join(lines[:25]), ephemeral=True)


@tail_group.command(name="setup", description="Download the Tailscale installer (admin must run it).")
async def ts_setup(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    if tailscale_mod.is_installed():
        await ia.response.send_message(
            "Tailscale is already installed on this PC. Open the tray icon to sign in.",
            ephemeral=True,
        )
        return
    await ia.response.defer(thinking=True, ephemeral=True)
    try:
        msi = await asyncio.to_thread(tailscale_mod.download_installer)
    except Exception as exc:
        await ia.followup.send(f"Download failed: {exc}", ephemeral=True)
        return
    await ia.followup.send(
        f"Installer saved to `{msi}`. Double-click it (admin), then sign in. "
        f"Then run `/tailscale status`.",
        ephemeral=True,
    )


# ------------------------------- /where --------------------------------------
@bot.tree.command(name="where", description="Locate this PC (address + Google Maps).")
async def standort_cmd(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await ia.response.defer(thinking=True, ephemeral=True)
    erg = await asyncio.to_thread(standort.ermittle_standort, 180)
    if not erg:
        await ia.followup.send("Could not determine location.", ephemeral=True)
        return
    lines = [
        f"**PC:** {erg.get('pc')}",
        f"**Address:** {erg.get('adresse') or '(unknown)'}",
        f"**Floor/Room:** {erg.get('stockwerk') or '(not set)'}",
        f"**Coords:** {erg.get('lat')}, {erg.get('lon')}",
        f"**Accuracy:** +- {erg.get('genauigkeit') or '?'} m",
        f"**Source:** {erg.get('quelle')}",
    ]
    if erg.get("maps"):
        lines.append(f"**Google Maps:** <{erg['maps']}>")
    await ia.followup.send("\n".join(lines), ephemeral=True)


# ------------------------------ /monitor -------------------------------------
mon_group = app_commands.Group(name="monitor", description="Live monitoring and alerts")


@mon_group.command(name="panel", description="Start a live panel that auto-updates.")
@app_commands.describe(seconds="Update interval (10-300 s, default 30).")
async def mon_panel(ia: discord.Interaction, seconds: int = 30) -> None:
    if not await _nur_admin(ia):
        return
    seconds = max(10, min(300, seconds))
    await ia.response.send_message(f"Live panel started (update every {seconds} s).", ephemeral=True)
    await monitoring.start_panel(ia, intervall_sek=seconds)


@mon_group.command(name="stop", description="Stop the live panel.")
async def mon_stopp(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    ok = await monitoring.stop_panel()
    await ia.response.send_message("Panel stopped." if ok else "No panel active.", ephemeral=True)


@mon_group.command(name="alerts_set", description="Alert thresholds for CPU/RAM/Disk in % (0 = off).")
@app_commands.describe(
    cpu="CPU % threshold (0 = off)",
    ram="RAM % threshold (0 = off)",
    disk="Disk % threshold (0 = off)",
    channel="Channel for warnings (empty = current channel)",
)
async def mon_alarme_setzen(
    ia: discord.Interaction,
    cpu: int = 0,
    ram: int = 0,
    disk: int = 0,
    channel: discord.TextChannel | None = None,
) -> None:
    if not await _nur_admin(ia):
        return
    schw = monitoring.AlarmSchwellen.laden()
    schw.cpu = cpu if cpu > 0 else None
    schw.ram = ram if ram > 0 else None
    schw.disk = disk if disk > 0 else None
    schw.kanal_id = (channel.id if channel else (ia.channel_id or 0)) or schw.kanal_id
    schw.speichern()
    await ia.response.send_message(
        f"Alerts set: CPU={schw.cpu}  RAM={schw.ram}  Disk={schw.disk}  "
        f"channel=<#{schw.kanal_id}>",
        ephemeral=True,
    )


@mon_group.command(name="alerts_off", description="Disable all alerts.")
async def mon_alarme_aus(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    schw = monitoring.AlarmSchwellen(cpu=None, ram=None, disk=None, kanal_id=None)
    schw.speichern()
    await ia.response.send_message("Alerts disabled.", ephemeral=True)


@mon_group.command(name="alerts", description="Show current alert thresholds.")
async def mon_alarme_status(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    schw = monitoring.AlarmSchwellen.laden()
    msg = (
        f"**Alerts**\n"
        f"CPU: {schw.cpu or 'off'}\nRAM: {schw.ram or 'off'}\nDisk: {schw.disk or 'off'}\n"
        f"Channel: {'<#' + str(schw.kanal_id) + '>' if schw.kanal_id else '(none)'}\n"
        f"Cooldown: {schw.cooldown_sek} s"
    )
    await ia.response.send_message(msg, ephemeral=True)


# ------------------------------- /system -------------------------------------
sys_group = app_commands.Group(name="system", description="Hardware, network, temperatures")


@sys_group.command(name="info", description="Hostname, OS, CPU model, RAM, uptime.")
async def sys_info(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    info = await asyncio.to_thread(sysinfo.basis_info)
    msg = (
        f"**PC:** {info['hostname']} - user: {info['benutzer']}\n"
        f"**OS:** {info['os']}\n"
        f"**CPU:** {info['cpu_modell']} - {info['cpu_kerne_logisch']} log./{info['cpu_kerne_physisch']} phys. cores  "
        f"@ {info['cpu_frequenz_mhz']:.0f} MHz, load {info['cpu_prozent']:.0f} %\n"
        f"**RAM:** {info['ram_benutzt_gb']:.1f} / {info['ram_gesamt_gb']:.1f} GB  ({info['ram_prozent']:.0f} %)\n"
        f"**Swap:** {info['swap_prozent']:.0f} % of {info['swap_gesamt_gb']:.1f} GB\n"
        f"**Booted:** {info['boot_zeit']}  -  up {info['laufzeit']}"
    )
    await ia.response.send_message(msg, ephemeral=True)


@sys_group.command(name="disks", description="Drive usage.")
async def sys_festplatten(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    disks = await asyncio.to_thread(sysinfo.festplatten)
    if not disks:
        await ia.response.send_message("No drives found.", ephemeral=True)
        return
    lines = [
        f"`{d['laufwerk']:<4}` **{d['prozent']:.0f} %** - free {d['frei_gb']:.1f} / {d['gesamt_gb']:.1f} GB  ({d['fs']})"
        for d in disks
    ]
    await ia.response.send_message("\n".join(lines), ephemeral=True)


@sys_group.command(name="net", description="All network interfaces.")
async def sys_netzwerk(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    liste = await asyncio.to_thread(sysinfo.netzwerk_interfaces)
    ext = await asyncio.to_thread(sysinfo.oeffentliche_ip)
    rows = []
    for n in liste:
        state = "UP" if n["oben"] else "down"
        rows.append(f"**{n['name']}** ({state})  v4=`{n['ip4'] or '-'}`  mac=`{n['mac'] or '-'}`  RX {n['rx_mb']} MB / TX {n['tx_mb']} MB")
    rows.append(f"\n**Public IP:** `{ext}`")
    await ia.response.send_message("\n".join(rows)[:1900], ephemeral=True)


@sys_group.command(name="gpu", description="GPU info (NVIDIA with load, otherwise just name).")
async def sys_gpu(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    gpus = await asyncio.to_thread(sysinfo.gpu_info)
    if not gpus:
        await ia.response.send_message("No GPU found.", ephemeral=True)
        return
    lines = []
    for g in gpus:
        if g["auslastung"] >= 0:
            lines.append(
                f"**{g['name']}** - {g['auslastung']:.0f} % - "
                f"VRAM {g['vram_benutzt_mb']}/{g['vram_gesamt_mb']} MB - {g['temperatur_c']:.0f} C  ({g['quelle']})"
            )
        else:
            lines.append(f"**{g['name']}**  ({g['quelle']})")
    await ia.response.send_message("\n".join(lines), ephemeral=True)


@sys_group.command(name="temps", description="CPU and mainboard temps (if sensors are available).")
async def sys_temps(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    t = await asyncio.to_thread(sysinfo.temperaturen)
    teile = []
    if t["cpu_c"] is not None:
        teile.append(f"CPU: {t['cpu_c']} C")
    if t["mb_c"] is not None:
        teile.append(f"Mainboard: {t['mb_c']} C")
    if not teile:
        await ia.response.send_message(
            "No temps available (install OpenHardwareMonitor for better data).",
            ephemeral=True,
        )
        return
    await ia.response.send_message(" - ".join(teile) + f" ({', '.join(t['quellen'])})", ephemeral=True)


@sys_group.command(name="battery", description="Battery status (laptops only).")
async def sys_akku(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    a = await asyncio.to_thread(sysinfo.akku)
    if not a:
        await ia.response.send_message("No battery (desktop PC).", ephemeral=True)
        return
    rest = f", ~{a['restzeit_minuten']} min left" if a["restzeit_minuten"] else ""
    await ia.response.send_message(
        f"Battery: **{a['prozent']:.0f} %**{'  (plugged in)' if a['am_strom'] else ''}{rest}", ephemeral=True
    )


@sys_group.command(name="usb", description="Connected USB devices.")
async def sys_usb(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    liste = await asyncio.to_thread(sysinfo.usb_geraete)
    text = "\n".join(f"- {x}" for x in liste) or "(none)"
    await ia.response.send_message(_codeblock(text), ephemeral=True)


@sys_group.command(name="windows", description="List open windows.")
async def sys_fenster(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    liste = await asyncio.to_thread(sysinfo.offene_fenster, 30)
    text = "\n".join(f"[{w['pid']}] {w['titel']}" for w in liste) or "(none)"
    await ia.response.send_message(_codeblock(text), ephemeral=True)


@sys_group.command(name="active", description="Window currently in the foreground.")
async def sys_aktiv(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    a = await asyncio.to_thread(sysinfo.aktives_fenster)
    await ia.response.send_message(
        f"**{a['titel']}**  (process `{a['prozess']}` PID {a['pid']})", ephemeral=True
    )


@sys_group.command(name="users", description="Currently logged-in users.")
async def sys_login(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    liste = await asyncio.to_thread(sysinfo.eingeloggte_user)
    await ia.response.send_message(_codeblock("\n".join(liste) or "(nobody)"), ephemeral=True)


@sys_group.command(name="wifi_pw", description="Saved Wi-Fi profiles + passwords on this PC.")
async def sys_wlan(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await ia.response.defer(thinking=True, ephemeral=True)
    liste = await asyncio.to_thread(system_erweitert.wlan_passwoerter)
    if not liste:
        await ia.followup.send("No Wi-Fi profiles found.", ephemeral=True)
        return
    lines = []
    for w in liste:
        pw = w["passwort"] or "(no key)"
        lines.append(f"{w['name']:<32}  {w.get('auth', ''):<20}  {pw}")
    await ia.followup.send(_codeblock("\n".join(lines)), ephemeral=True)


@sys_group.command(name="programs", description="Installed programs (max 60).")
async def sys_progs(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    await ia.response.defer(thinking=True, ephemeral=True)
    lst = await asyncio.to_thread(system_erweitert.installierte_programme, 60)
    if not lst:
        await ia.followup.send("No programs found.", ephemeral=True)
        return
    lines = [f"{p['name']}  {p['version']}  ({p['publisher']})" for p in lst]
    await ia.followup.send(_codeblock("\n".join(lines)), ephemeral=True)


@sys_group.command(name="conn", description="Active network connections (TCP/UDP).")
async def sys_conn(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    liste = await asyncio.to_thread(system_erweitert.netzwerk_verbindungen, 40)
    if not liste:
        await ia.response.send_message("No connections readable.", ephemeral=True)
        return
    lines = [f"{c['typ']:<4} {c['status']:<12} {c['lokal']:<22} -> {c['entfernt']:<22} {c['prozess']}" for c in liste]
    await ia.response.send_message(_codeblock("\n".join(lines)), ephemeral=True)


@sys_group.command(name="cores", description="Load per CPU core.")
async def sys_cpk(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    werte = await asyncio.to_thread(system_erweitert.cpu_pro_kern)
    lines = [f"Core {i:>2}: {v:5.1f} %  {'#' * int(v / 5)}" for i, v in enumerate(werte)]
    await ia.response.send_message(_codeblock("\n".join(lines)), ephemeral=True)


# -------------------------------- /proc --------------------------------------
proz_group = app_commands.Group(name="proc", description="List, find, kill, start processes")


@proz_group.command(name="top", description="Top processes by CPU or RAM.")
@app_commands.describe(sort="cpu or ram", count="how many (1-25)")
@app_commands.choices(sort=[
    app_commands.Choice(name="CPU", value="cpu"),
    app_commands.Choice(name="RAM", value="ram"),
])
async def proz_top(ia: discord.Interaction, sort: app_commands.Choice[str], count: int = 10) -> None:
    if not await _nur_in_guild(ia):
        return
    await ia.response.defer(thinking=True, ephemeral=True)
    count = max(1, min(25, count))
    rows = await asyncio.to_thread(prozess.top_prozesse, sort.value, count)
    header = f"{'PID':>6}  {'CPU%':>5}  {'RAM MB':>8}  Name"
    lines = [header, "-" * len(header)]
    for r in rows:
        lines.append(f"{r['pid']:>6}  {r['cpu']:>5.1f}  {r['ram_mb']:>8.1f}  {r['name']}")
    await ia.followup.send(_codeblock("\n".join(lines)), ephemeral=True)


@proz_group.command(name="find", description="Find processes by name.")
async def proz_suchen(ia: discord.Interaction, name: str) -> None:
    if not await _nur_in_guild(ia):
        return
    treffer = await asyncio.to_thread(prozess.suchen, name)
    if not treffer:
        await ia.response.send_message(f"No processes matching '{name}'.", ephemeral=True)
        return
    lines = [f"{r['pid']:>6}  {r['name']}  ({r['user']})" for r in treffer[:30]]
    await ia.response.send_message(_codeblock("\n".join(lines)), ephemeral=True)


@proz_group.command(name="kill", description="Kill a process by PID.")
@app_commands.describe(pid="Process ID", force="true = kill immediately")
async def proz_beenden(ia: discord.Interaction, pid: int, force: bool = False) -> None:
    if not await _nur_admin(ia):
        return
    ok, msg = await asyncio.to_thread(prozess.beenden, pid, force)
    await ia.response.send_message(msg, ephemeral=True)


@proz_group.command(name="run", description="Start a program from a path.")
async def proz_starten(ia: discord.Interaction, path: str, args: str = "") -> None:
    if not await _nur_admin(ia):
        return
    ok, msg = await asyncio.to_thread(prozess.starten, path, args)
    await ia.response.send_message(msg, ephemeral=True)


# ------------------------------- /service ------------------------------------
dienst_group = app_commands.Group(name="service", description="Windows services")


@dienst_group.command(name="status", description="Status of a service.")
async def dienst_status(ia: discord.Interaction, name: str) -> None:
    if not await _nur_in_guild(ia):
        return
    d = await asyncio.to_thread(dienst.status, name)
    if not d:
        await ia.response.send_message(f"Service '{name}' not found.", ephemeral=True)
        return
    await ia.response.send_message(
        f"**{d.get('DisplayName') or d.get('Name')}** ({d.get('Name')})\n"
        f"Status: {d.get('Status')} - StartType: {d.get('StartType')}",
        ephemeral=True,
    )


@dienst_group.command(name="start", description="Start a service.")
async def dienst_start_cmd(ia: discord.Interaction, name: str) -> None:
    if not await _nur_admin(ia):
        return
    ok, msg = await asyncio.to_thread(dienst.start, name)
    await ia.response.send_message(msg, ephemeral=True)


@dienst_group.command(name="stop", description="Stop a service.")
async def dienst_stop_cmd(ia: discord.Interaction, name: str) -> None:
    if not await _nur_admin(ia):
        return
    ok, msg = await asyncio.to_thread(dienst.stop, name)
    await ia.response.send_message(msg, ephemeral=True)


@dienst_group.command(name="list", description="All running services.")
async def dienst_liste(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    lst = await asyncio.to_thread(dienst.liste_laufend, 30)
    text = "\n".join(f"{d.get('Name')} - {d.get('DisplayName')}" for d in lst) or "(none)"
    await ia.response.send_message(_codeblock(text), ephemeral=True)


# --------------------------------- /file -------------------------------------
datei_group = app_commands.Group(name="file", description="File browser")


@datei_group.command(name="list", description="List folder contents.")
async def datei_ordner(ia: discord.Interaction, path: str) -> None:
    if not await _nur_admin(ia):
        return
    try:
        liste = await asyncio.to_thread(datei_mod.ordner, path, 60)
    except Exception as exc:
        await ia.response.send_message(f"Error: {exc}", ephemeral=True)
        return
    lines = []
    for e in liste:
        when = _dt.datetime.fromtimestamp(e["geaendert"]).strftime("%d.%m.%y %H:%M")
        size = f"{e['groesse_mb']:>8.2f} MB" if e["groesse_mb"] is not None else "       <DIR>"
        lines.append(f"{size}  {when}  {e['name']}")
    await ia.response.send_message(_codeblock("\n".join(lines)), ephemeral=True)


@datei_group.command(name="get", description="Upload a PC file to Discord.")
async def datei_herunterladen(ia: discord.Interaction, path: str) -> None:
    if not await _nur_admin(ia):
        return
    try:
        p = await asyncio.to_thread(datei_mod.datei, path)
        max_mb = 10
        if p.stat().st_size > max_mb * 1024 * 1024:
            await ia.response.send_message(
                f"File > {max_mb} MB (Discord limit). Split, zip, or use Nitro.",
                ephemeral=True,
            )
            return
        await ia.response.send_message(file=discord.File(str(p)), ephemeral=True)
    except Exception as exc:
        await ia.response.send_message(f"Error: {exc}", ephemeral=True)


@datei_group.command(name="size", description="Compute folder size.")
async def datei_groesse(ia: discord.Interaction, path: str) -> None:
    if not await _nur_admin(ia):
        return
    await ia.response.defer(thinking=True, ephemeral=True)
    try:
        g = await asyncio.to_thread(datei_mod.groesse, path)
    except Exception as exc:
        await ia.followup.send(f"Error: {exc}", ephemeral=True)
        return
    await ia.followup.send(
        f"**{g['pfad']}**\nSize: {g['groesse_mb']} MB - files: {g['dateien']} - folders: {g['ordner']}",
        ephemeral=True,
    )


# ---------------------------------- /pc --------------------------------------
pc_group = app_commands.Group(name="pc", description="General PC control")


@pc_group.command(name="info", description="Compact: hostname, IP, CPU/RAM load.")
async def pc_info_cmd(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    info = await asyncio.to_thread(pc_control.pc_info)
    msg = (
        f"**PC:** {info['name']}  user: {info['benutzer']}\n"
        f"**OS:** {info['os']}\n"
        f"**IP (LAN):** {info['ip_lokal']}\n"
        f"**CPU:** {info['cpu_prozent']} %  RAM: {info['ram_prozent']} %\n"
        f"**Booted:** {info['hochgefahren']}"
    )
    await ia.response.send_message(msg, ephemeral=True)


@pc_group.command(name="shot", description="Screenshot of all monitors.")
async def pc_shot(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await ia.response.defer(ephemeral=True, thinking=True)
    import tempfile

    target = Path(tempfile.gettempdir()) / f"moonstream_shot_{ia.id}.png"
    try:
        await asyncio.to_thread(pc_control.screenshot, target)
        await ia.followup.send(file=discord.File(str(target)), ephemeral=True)
    except Exception as exc:
        await ia.followup.send(f"Screenshot failed: {exc}", ephemeral=True)
    finally:
        try:
            target.unlink(missing_ok=True)
        except Exception:
            pass


@pc_group.command(name="shutdown", description="Shut down the PC in <sec> seconds.")
async def pc_shutdown(ia: discord.Interaction, sec: int = 30) -> None:
    if not await _nur_admin(ia):
        return
    sec = max(0, min(600, sec))
    await asyncio.to_thread(pc_control.shutdown, sec)
    await ia.response.send_message(f"PC shutting down in {sec} s. Cancel: **/pc cancel**.", ephemeral=True)


@pc_group.command(name="reboot", description="Reboot the PC in <sec> seconds.")
async def pc_reboot(ia: discord.Interaction, sec: int = 30) -> None:
    if not await _nur_admin(ia):
        return
    sec = max(0, min(600, sec))
    await asyncio.to_thread(pc_control.reboot, sec)
    await ia.response.send_message(f"PC rebooting in {sec} s. Cancel: **/pc cancel**.", ephemeral=True)


@pc_group.command(name="cancel", description="Cancel a scheduled shutdown/reboot.")
async def pc_abort(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await asyncio.to_thread(pc_control.abort_shutdown)
    await ia.response.send_message("Cancelled.", ephemeral=True)


@pc_group.command(name="lock", description="Lock the PC.")
async def pc_lock(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await asyncio.to_thread(pc_control.lock)
    await ia.response.send_message("Locked.", ephemeral=True)


@pc_group.command(name="clip_read", description="Read clipboard text.")
async def pc_clip_r(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    try:
        txt = await asyncio.to_thread(clipboard_mod.lesen)
    except Exception as exc:
        await ia.response.send_message(f"Error: {exc}", ephemeral=True)
        return
    await ia.response.send_message(_codeblock(txt) if txt else "(empty)", ephemeral=True)


@pc_group.command(name="clip_write", description="Set clipboard text.")
async def pc_clip_w(ia: discord.Interaction, text: str) -> None:
    if not await _nur_admin(ia):
        return
    try:
        await asyncio.to_thread(clipboard_mod.schreiben, text)
    except Exception as exc:
        await ia.response.send_message(f"Error: {exc}", ephemeral=True)
        return
    await ia.response.send_message("Written to clipboard.", ephemeral=True)


@pc_group.command(name="notify", description="Show a Windows notification on the PC.")
async def pc_benachrichtigung(ia: discord.Interaction, title: str, text: str) -> None:
    if not await _nur_admin(ia):
        return
    await asyncio.to_thread(toast.toast, title, text)
    await ia.response.send_message("Notification sent.", ephemeral=True)


@pc_group.command(name="say", description="Make the PC speak via TTS.")
async def pc_sprechen(ia: discord.Interaction, text: str, speed: int = 0) -> None:
    if not await _nur_admin(ia):
        return
    await asyncio.to_thread(toast.sprich, text, speed)
    await ia.response.send_message("Speaking.", ephemeral=True)


@pc_group.command(name="type", description="Type text on the PC (keyboard simulation).")
async def pc_tippen(ia: discord.Interaction, text: str, delay_ms: int = 5) -> None:
    if not await _nur_admin(ia):
        return
    await asyncio.to_thread(eingabe.tippen, text, delay_ms)
    await ia.response.send_message(f"Typed: {len(text)} chars.", ephemeral=True)


@pc_group.command(name="hotkey", description="Press a hotkey, e.g. 'ctrl+c', 'alt+tab', 'win+r'.")
async def pc_kombi(ia: discord.Interaction, keys: str) -> None:
    if not await _nur_admin(ia):
        return
    try:
        await asyncio.to_thread(eingabe.tastenkombi, keys)
    except Exception as exc:
        await ia.response.send_message(f"Error: {exc}", ephemeral=True)
        return
    await ia.response.send_message(f"`{keys}` pressed.", ephemeral=True)


@pc_group.command(name="click", description="Mouse click at position (no x/y = current position).")
@app_commands.choices(button=[
    app_commands.Choice(name="left", value="links"),
    app_commands.Choice(name="right", value="rechts"),
    app_commands.Choice(name="middle", value="mitte"),
])
async def pc_maus_klick(ia: discord.Interaction,
                        button: app_commands.Choice[str] | None = None,
                        x: int | None = None, y: int | None = None,
                        double: bool = False) -> None:
    if not await _nur_admin(ia):
        return
    if x is not None and y is not None:
        await asyncio.to_thread(eingabe.maus_bewegen, x, y)
    btn = button.value if button else "links"
    await asyncio.to_thread(eingabe.maus_klick, btn, double)
    pos = await asyncio.to_thread(eingabe.maus_position)
    await ia.response.send_message(f"Click ({btn}{', double' if double else ''}) at {pos}.", ephemeral=True)


@pc_group.command(name="scroll", description="Scroll the mouse wheel (positive = up, negative = down).")
async def pc_maus_scroll(ia: discord.Interaction, units: int = 120) -> None:
    if not await _nur_admin(ia):
        return
    await asyncio.to_thread(eingabe.maus_scroll, units)
    await ia.response.send_message(f"Scrolled: {units}.", ephemeral=True)


@pc_group.command(name="vol", description="Set master volume (0-100 %).")
async def pc_lautstaerke(ia: discord.Interaction, percent: int) -> None:
    if not await _nur_admin(ia):
        return
    try:
        await asyncio.to_thread(eingabe.lautstaerke_setzen, percent)
    except Exception as exc:
        await ia.response.send_message(f"Error: {exc}", ephemeral=True)
        return
    ist = await asyncio.to_thread(eingabe.lautstaerke_lesen)
    await ia.response.send_message(f"Volume: **{ist} %**.", ephemeral=True)


@pc_group.command(name="mute", description="Mute audio on/off.")
async def pc_stumm(ia: discord.Interaction, on: bool) -> None:
    if not await _nur_admin(ia):
        return
    try:
        await asyncio.to_thread(eingabe.stumm_setzen, on)
    except Exception as exc:
        await ia.response.send_message(f"Error: {exc}", ephemeral=True)
        return
    await ia.response.send_message(f"Mute: {'on' if on else 'off'}.", ephemeral=True)


@pc_group.command(name="wallpaper", description="Set desktop wallpaper.")
async def pc_wallpaper(ia: discord.Interaction, path: str) -> None:
    if not await _nur_admin(ia):
        return
    try:
        ok = await asyncio.to_thread(eingabe.wallpaper_setzen, path)
    except Exception as exc:
        await ia.response.send_message(f"Error: {exc}", ephemeral=True)
        return
    await ia.response.send_message("Wallpaper set." if ok else "Could not set.", ephemeral=True)


@pc_group.command(name="screen_off", description="Turn the monitor off (power save).")
async def pc_bs_aus(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await asyncio.to_thread(eingabe.bildschirm_aus)
    await ia.response.send_message("Monitor off.", ephemeral=True)


@pc_group.command(name="screen_on", description="Wake the monitor.")
async def pc_bs_an(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await asyncio.to_thread(eingabe.bildschirm_an)
    await ia.response.send_message("Monitor on.", ephemeral=True)


@pc_group.command(name="upload", description="Upload a file from Discord to the PC.")
async def pc_datei_hochladen(ia: discord.Interaction, attachment: discord.Attachment, folder: str = "") -> None:
    if not await _nur_admin(ia):
        return
    import os
    from pathlib import Path as _P

    await ia.response.defer(ephemeral=True, thinking=True)
    if folder.strip():
        base = _P(os.path.expandvars(os.path.expanduser(folder))).resolve()
    else:
        base = _P(os.path.expandvars("%USERPROFILE%")) / "Downloads"
    base.mkdir(parents=True, exist_ok=True)
    ziel = base / attachment.filename
    try:
        await attachment.save(ziel)
    except Exception as exc:
        await ia.followup.send(f"Error: {exc}", ephemeral=True)
        return
    await ia.followup.send(f"Saved: `{ziel}` ({attachment.size} bytes).", ephemeral=True)


# -------------------------------- /update ------------------------------------
update_group = app_commands.Group(name="update", description="Auto-update via GitHub")


@update_group.command(name="check", description="Check for a new version (without installing).")
async def upd_pruefen(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await ia.response.defer(thinking=True, ephemeral=True)
    info = await asyncio.to_thread(updater.pruefe_neues_release)
    if info is None:
        await ia.followup.send(f"On version **{__version__}**. No newer release.", ephemeral=True)
        return
    notes = (info.get("notes") or "")[:900]
    await ia.followup.send(
        f"New version **{info['version']}** available (currently {__version__}).\n"
        f"Install with **/update now**.\n\n{_codeblock(notes) if notes else ''}",
        ephemeral=True,
    )


@update_group.command(name="now", description="Install the newest version now (bot will restart).")
async def upd_jetzt(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    if not updater.ist_gepackt():
        await ia.response.send_message("Auto-update only works in the packaged EXE.", ephemeral=True)
        return
    await ia.response.send_message("Installing update - bot will restart ...", ephemeral=True)
    ok, msg = await asyncio.to_thread(updater.auto_update_versuchen)
    if not ok:
        try:
            await ia.followup.send(msg, ephemeral=True)
        except Exception:
            pass


@update_group.command(name="auto", description="Auto-install on new release on/off.")
async def upd_auto(ia: discord.Interaction, on: bool) -> None:
    if not await _nur_admin(ia):
        return
    config.set_update_auto_install(on)
    await ia.response.send_message(f"Auto-install: {'on' if on else 'off'}.", ephemeral=True)


@update_group.command(name="channel", description="Set the channel for update announcements.")
async def upd_kanal(ia: discord.Interaction, channel: discord.TextChannel | None = None) -> None:
    if not await _nur_admin(ia):
        return
    config.set_update_kanal(channel.id if channel else None)
    await ia.response.send_message(
        f"Update channel: {'<#' + str(channel.id) + '>' if channel else '(default)'}", ephemeral=True
    )


@update_group.command(name="repo", description="GitHub repo for auto-update (owner/name).")
async def upd_repo(ia: discord.Interaction, repo: str) -> None:
    if not await _nur_admin(ia):
        return
    config.set_update_repo(repo)
    await ia.response.send_message(f"Update repo set: `{repo}`", ephemeral=True)


# ---------------------------------- /rec -------------------------------------
rec_group = app_commands.Group(name="rec", description="Media capture: mic, webcam, screen")


@rec_group.command(name="mic", description="Record the mic for N seconds and post the WAV.")
@app_commands.describe(seconds="1-60", device="Device index (see /rec mics), empty = default")
async def rec_mic(ia: discord.Interaction, seconds: float = 5.0, device: int | None = None) -> None:
    if not await _nur_admin(ia):
        return
    await ia.response.defer(thinking=True, ephemeral=True)
    try:
        wav = await asyncio.to_thread(aufnahme.mikrofon_aufnehmen, seconds, device)
    except Exception as exc:
        await ia.followup.send(f"Recording failed: {exc}", ephemeral=True)
        return
    try:
        await ia.followup.send(file=discord.File(str(wav)), ephemeral=True)
    finally:
        try:
            wav.unlink(missing_ok=True)
        except Exception:
            pass


@rec_group.command(name="mics", description="List all microphones / input devices.")
async def rec_mic_list(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    liste = await asyncio.to_thread(aufnahme.mikrofon_liste)
    if not liste:
        await ia.response.send_message("No input devices found.", ephemeral=True)
        return
    lines = [f"{d['id']:>3}: {d['name']} ({d['channels']} ch)" for d in liste]
    await ia.response.send_message(_codeblock("\n".join(lines)), ephemeral=True)


@rec_group.command(name="cam", description="Take a photo with the webcam.")
async def rec_cam(ia: discord.Interaction, camera: int = 0) -> None:
    if not await _nur_admin(ia):
        return
    await ia.response.defer(thinking=True, ephemeral=True)
    try:
        jpg = await asyncio.to_thread(aufnahme.webcam_foto, camera)
    except Exception as exc:
        await ia.followup.send(f"Webcam error: {exc}", ephemeral=True)
        return
    try:
        await ia.followup.send(file=discord.File(str(jpg)), ephemeral=True)
    finally:
        try:
            jpg.unlink(missing_ok=True)
        except Exception:
            pass


@rec_group.command(name="gif", description="Record the screen as an animated GIF.")
@app_commands.describe(seconds="1-30", fps="1-15", monitor="1, 2, ... (empty = all combined)")
async def rec_scr_gif(ia: discord.Interaction, seconds: float = 5.0, fps: int = 5, monitor: int | None = None) -> None:
    if not await _nur_admin(ia):
        return
    await ia.response.defer(thinking=True, ephemeral=True)
    try:
        gif = await asyncio.to_thread(aufnahme.screen_gif, seconds, fps, monitor, 960)
    except Exception as exc:
        await ia.followup.send(f"Recording error: {exc}", ephemeral=True)
        return
    try:
        if gif.stat().st_size > 10 * 1024 * 1024:
            await ia.followup.send(
                f"GIF too big for Discord ({gif.stat().st_size // 1024 // 1024} MB). "
                "Use fewer seconds / lower fps.", ephemeral=True)
        else:
            await ia.followup.send(file=discord.File(str(gif)), ephemeral=True)
    finally:
        try:
            gif.unlink(missing_ok=True)
        except Exception:
            pass


@rec_group.command(name="png", description="Single screenshot (all monitors or one).")
async def rec_scr_png(ia: discord.Interaction, monitor: int | None = None) -> None:
    if not await _nur_admin(ia):
        return
    await ia.response.defer(ephemeral=True, thinking=True)
    try:
        png = await asyncio.to_thread(aufnahme.screen_png, monitor)
    except Exception as exc:
        await ia.followup.send(f"Error: {exc}", ephemeral=True)
        return
    try:
        await ia.followup.send(file=discord.File(str(png)), ephemeral=True)
    finally:
        try:
            png.unlink(missing_ok=True)
        except Exception:
            pass


@rec_group.command(name="screens", description="How many monitors are connected?")
async def rec_mon_count(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    n = await asyncio.to_thread(aufnahme.monitor_anzahl)
    await ia.response.send_message(f"Connected: {n} monitor(s).", ephemeral=True)


# --------------------------------- /apps -------------------------------------
apps_group = app_commands.Group(name="apps", description="Minimize, close, uninstall apps")


@apps_group.command(name="min_all", description="Minimize all windows (Win+D).")
async def apps_min(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await asyncio.to_thread(apps_mod.alle_minimieren)
    await ia.response.send_message("All minimized.", ephemeral=True)


@apps_group.command(name="restore", description="Undo 'minimize all'.")
async def apps_restore(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await asyncio.to_thread(apps_mod.alle_wiederherstellen)
    await ia.response.send_message("Windows restored.", ephemeral=True)


@apps_group.command(name="close_title", description="Close windows whose title contains this text.")
async def apps_close_title(ia: discord.Interaction, title: str) -> None:
    if not await _nur_admin(ia):
        return
    treffer = await asyncio.to_thread(apps_mod.schliessen_nach_titel, title)
    if not treffer:
        await ia.response.send_message(f"No window matching '{title}'.", ephemeral=True)
        return
    lines = [f"{'OK' if t['ok'] else 'FAIL'}  [{t['pid']}] {t['titel']}" for t in treffer]
    await ia.response.send_message(_codeblock("\n".join(lines)), ephemeral=True)


@apps_group.command(name="close_pid", description="Gracefully close all windows of a process.")
async def apps_close_pid(ia: discord.Interaction, pid: int) -> None:
    if not await _nur_admin(ia):
        return
    anz, name = await asyncio.to_thread(apps_mod.schliessen_pid, pid)
    await ia.response.send_message(
        f"Closed {anz} window(s) of '{name}' (PID {pid})." if anz else f"PID {pid} has no visible window.",
        ephemeral=True,
    )


@apps_group.command(name="close_all", description="Close ALL visible windows (Explorer stays).")
async def apps_close_all(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    liste = await asyncio.to_thread(apps_mod.alle_sichtbaren_schliessen, True)
    if not liste:
        await ia.response.send_message("Nothing to close.", ephemeral=True)
        return
    ok = sum(1 for t in liste if t["ok"])
    await ia.response.send_message(
        f"Closed {ok}/{len(liste)} windows "
        f"(skipped: Explorer, taskbar, this bot).",
        ephemeral=True,
    )


@apps_group.command(name="uninstall", description="Uninstall a program (winget, falls back to registry).")
@app_commands.describe(name_or_id="Display name or winget ID, e.g. 'VLC' or 'VideoLAN.VLC'")
async def apps_uninstall(ia: discord.Interaction, name_or_id: str) -> None:
    if not await _nur_admin(ia):
        return
    await ia.response.defer(thinking=True, ephemeral=True)
    ok, msg = await asyncio.to_thread(apps_mod.deinstallieren, name_or_id)
    await ia.followup.send(("OK: " if ok else "Error: ") + msg, ephemeral=True)


# ---------------------------------- /bot -------------------------------------
bot_group = app_commands.Group(name="bot", description="The bot itself: version, restart, log")


@bot_group.command(name="version", description="Show bot version.")
async def bot_version(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    await ia.response.send_message(
        f"MoonStreamBot **v{__version__}** on `{config.get_machine_name()}`",
        ephemeral=True,
    )


@bot_group.command(name="restart", description="Restart the bot (process is replaced).")
async def bot_restart(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await ia.response.send_message("Restarting ...", ephemeral=True)

    import os
    import subprocess
    import sys as _sys

    exe = _sys.executable
    if updater.ist_gepackt():
        subprocess.Popen(
            [exe],
            cwd=str(Path(exe).parent),
            creationflags=0x00000008,  # DETACHED
            close_fds=True,
        )
        await asyncio.sleep(0.5)
        os._exit(0)
    else:
        await ia.followup.send("(Dev mode) Restart only in packaged EXE.", ephemeral=True)


@bot_group.command(name="log", description="Show the last log lines.")
async def bot_log(ia: discord.Interaction, lines: int = 20) -> None:
    if not await _nur_admin(ia):
        return
    from .paths import runtime_root as _rr

    p = _rr() / "bot.log"
    if not p.exists():
        await ia.response.send_message("No log file.", ephemeral=True)
        return
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        await ia.response.send_message(f"Error: {exc}", ephemeral=True)
        return
    tail = "\n".join(text.splitlines()[-max(1, min(200, lines)):])
    await ia.response.send_message(_codeblock(tail), ephemeral=True)


# -------- Multi-PC --------
@bot_group.command(name="machine", description="Show or set this PC's name.")
async def bot_machine(ia: discord.Interaction, new_name: str | None = None) -> None:
    if not await _nur_admin(ia):
        return
    if new_name is None:
        aktuell = config.get_machine_name()
        await ia.response.send_message(
            f"Machine name: **{aktuell}**\n"
            f"To change: `/bot machine new_name:<name>` (a-z, 0-9, `-_.` only)",
            ephemeral=True,
        )
        return
    config.set_machine_name(new_name)
    await ia.response.send_message(
        f"Machine name set: **{config.get_machine_name()}**", ephemeral=True
    )


@bot_group.command(name="bind", description="Bind this bot to one channel (multi-PC setup).")
async def bot_kanal_binden(
    ia: discord.Interaction, channel: discord.TextChannel | None = None
) -> None:
    """When set, this bot only answers in that channel. Each PC can have its own."""
    if not await _nur_admin(ia):
        return
    if channel is None:
        config.set_command_channel_id(None)
        await ia.response.send_message(
            "Unbound - bot now answers in all channels.",
            ephemeral=True,
        )
        return
    config.set_command_channel_id(channel.id)
    await ia.response.send_message(
        f"Bot ({config.get_machine_name()}) now only answers in {channel.mention}.",
        ephemeral=True,
    )


@bot_group.command(name="heartbeat", description="Turn the status pulse on/off.")
async def bot_heartbeat(ia: discord.Interaction, on: bool) -> None:
    if not await _nur_admin(ia):
        return
    config.set_heartbeat_enabled(on)
    await ia.response.send_message(
        f"Heartbeat is now **{'ON' if on else 'OFF'}**. Takes effect after `/bot restart`.",
        ephemeral=True,
    )


@bot_group.command(name="status_channel", description="Channel for heartbeats (default: #homectrl-status).")
async def bot_status_kanal(
    ia: discord.Interaction, channel: discord.TextChannel | None = None
) -> None:
    if not await _nur_admin(ia):
        return
    if channel is None:
        config.set_heartbeat_channel_id(None)
        await ia.response.send_message(
            f"Status channel reset. Defaults: "
            f"#{config.get_heartbeat_channel_name()} or #homectrl-status.",
            ephemeral=True,
        )
        return
    config.set_heartbeat_channel_id(channel.id)
    await ia.response.send_message(
        f"Heartbeats go to {channel.mention} (machine={config.get_machine_name()}).",
        ephemeral=True,
    )


@bot_group.command(name="autostart", description="Start the bot at Windows login on/off.")
@app_commands.describe(on="true = start with Windows, false = don't", status="just show the current state")
async def bot_autostart(ia: discord.Interaction, on: bool | None = None, status: bool = False) -> None:
    if not await _nur_admin(ia):
        return
    if on is None or status:
        aktiv = await asyncio.to_thread(autostart.is_enabled)
        pfad = await asyncio.to_thread(autostart.current_path)
        await ia.response.send_message(
            f"Autostart: **{'ON' if aktiv else 'OFF'}**"
            + (f"\nPath: `{pfad}`" if pfad else ""),
            ephemeral=True,
        )
        return
    if on:
        try:
            p = await asyncio.to_thread(autostart.enable)
        except Exception as exc:
            await ia.response.send_message(f"Error: {exc}", ephemeral=True)
            return
        await ia.response.send_message(f"Autostart: ON\n`{p}`", ephemeral=True)
    else:
        ok = await asyncio.to_thread(autostart.disable)
        await ia.response.send_message("Autostart: OFF" if ok else "Autostart was not set.", ephemeral=True)


@bot_group.command(name="peers", description="List all MoonStream/HomeCtrl instances in the status channel.")
async def bot_peers(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    await ia.response.defer(ephemeral=True, thinking=True)
    ch = await heartbeat._finde_status_channel(ia.client)
    if ch is None:
        await ia.followup.send(
            f"No status channel found (looked for #{config.get_heartbeat_channel_name()}).",
            ephemeral=True,
        )
        return
    import re
    import time as _t
    hb_re = re.compile(r"\[hb\]\s+(\S+?)@(\S+?)\s+ts=(\d+)")
    neueste: dict[tuple[str, str], int] = {}
    async for msg in ch.history(limit=200):
        m = hb_re.match(msg.content)
        if m:
            key = (m.group(1), m.group(2))
            ts = int(m.group(3))
            if ts > neueste.get(key, 0):
                neueste[key] = ts
    jetzt = int(_t.time())
    if not neueste:
        await ia.followup.send("No heartbeats found.", ephemeral=True)
        return
    zeilen = ["**Instances in status channel:**"]
    for (rolle, machine), ts in sorted(neueste.items(), key=lambda x: -x[1]):
        alter = jetzt - ts
        if alter < 90:
            icon = "🟢"
        elif alter < 600:
            icon = "🟡"
        else:
            icon = "🔴"
        zeilen.append(f"{icon} `{rolle}@{machine}` - last pulse {alter}s ago")
    await ia.followup.send("\n".join(zeilen), ephemeral=True)


# ---------------------------------- /help ------------------------------------
@bot.tree.command(name="help", description="Show all commands.")
async def hilfe_cmd(ia: discord.Interaction) -> None:
    text = (
        f"**MoonStreamBot v{__version__}** on `{config.get_machine_name()}`\n\n"
        "**Stream (browser, Cloudflare):** `/stream start|stop|status`, `/stream remote on|off`\n"
        "**Moonlight (host side):** `/moonlight start|stop|status|host|client`\n"
        "**Moonlight (this PC as viewer):** `/moonlight setup|hosts|pair|connect|disconnect`\n"
        "**Tailscale (VPN across networks):** `/tailscale setup|status|ip|peers`\n"
        "**Location:** `/where`\n"
        "**Monitor:** `/monitor panel [seconds]`, `/monitor stop`, "
        "`/monitor alerts_set cpu ram disk [channel]`, `/monitor alerts_off|alerts`\n"
        "**System:** `/system info|disks|net|gpu|temps|battery|usb|windows|active|users|wifi_pw|programs|conn|cores`\n"
        "**Processes:** `/proc top sort:cpu|ram`, `/proc find`, `/proc kill pid`, `/proc run path`\n"
        "**Services:** `/service status|start|stop name`, `/service list`\n"
        "**Files:** `/file list path`, `/file get path`, `/file size path`\n"
        "**PC:** `/pc info|shot|shutdown|reboot|cancel|lock|clip_read|clip_write|notify|say|type|hotkey|click|scroll|vol|mute|wallpaper|screen_off|screen_on|upload`\n"
        "**Update:** `/update check|now|auto|channel|repo`\n"
        "**Record:** `/rec mic|mics|cam|gif|png|screens`\n"
        "**Apps:** `/apps min_all|restore|close_title|close_pid|close_all|uninstall`\n"
        "**Bot:** `/bot version|restart|log|machine|bind|heartbeat|status_channel|peers|autostart`"
    )
    await ia.response.send_message(text, ephemeral=True)


# ---------------------------------- Loops ------------------------------------
async def _update_loop(client: discord.Client) -> None:
    """Prueft periodisch auf neues Release und spielt es ein, wenn Auto-Install aktiv ist."""
    await client.wait_until_ready()
    # Einmal direkt nach Start (nach 60 s), danach im konfigurierten Intervall.
    first = True
    while not client.is_closed():
        try:
            await asyncio.sleep(60 if first else max(5, config.get_update_check_minuten()) * 60)
            first = False
            if not config.get_update_repo():
                continue
            info = await asyncio.to_thread(updater.pruefe_neues_release)
            if not info:
                continue
            kanal_id = config.get_update_kanal() or config.get_channel_id()
            if kanal_id:
                try:
                    ch = client.get_channel(int(kanal_id)) or await client.fetch_channel(int(kanal_id))
                    if ch:
                        await ch.send(
                            f":arrow_double_up: **New version {info['version']} available** "
                            f"(currently {__version__}). "
                            f"{'Installing ...' if config.get_update_auto_install() else 'Install with **/update now**.'}"
                        )
                except Exception:
                    pass
            if config.get_update_auto_install() and updater.ist_gepackt():
                try:
                    await asyncio.to_thread(updater.auto_update_versuchen)
                except Exception as exc:
                    log.warning("Auto-update failed: %s", exc)
        except asyncio.CancelledError:
            return
        except Exception as exc:
            log.warning("Update-Loop: %s", exc)


# ---------------------------------- Lifecycle --------------------------------
@bot.event
async def on_ready() -> None:  # type: ignore[override]
    assert bot.user is not None
    log.info("MoonStreamBot v%s online as %s (ID %s)", __version__, bot.user, bot.user.id)
    # Toast once on first ready (not on reconnects) so the user knows the
    # bot started even without a console window.
    if not getattr(bot, "_toast_shown", False):
        try:
            await asyncio.to_thread(
                toast.toast,
                f"MoonStreamBot v{__version__}",
                f"Online as {config.get_machine_name()} - use /help in Discord.",
            )
        except Exception:
            pass
        try:
            await first_run.maybe_announce(bot)
        except Exception:
            log.warning("first-run announcement failed", exc_info=True)
        bot._toast_shown = True  # type: ignore[attr-defined]


async def _run() -> int:
    bot.tree.add_command(stream_group)
    bot.tree.add_command(ml_group)
    bot.tree.add_command(mon_group)
    bot.tree.add_command(sys_group)
    bot.tree.add_command(proz_group)
    bot.tree.add_command(dienst_group)
    bot.tree.add_command(datei_group)
    bot.tree.add_command(pc_group)
    bot.tree.add_command(update_group)
    bot.tree.add_command(rec_group)
    bot.tree.add_command(apps_group)
    bot.tree.add_command(bot_group)
    bot.tree.add_command(tail_group)

    # Aufraeumen von alten EXE-Versionen nach Update
    try:
        updater._cleanup_alt()  # type: ignore[attr-defined]
    except Exception:
        pass

    token = config.get_token()
    if not token:
        print("  Kein Token gespeichert. Starte zuerst:  MoonStreamBot.exe --setup")
        return 2
    if not config.get_guild_id():
        print("  Keine Server-ID gespeichert. Starte zuerst:  MoonStreamBot.exe --setup")
        return 2

    try:
        await bot.start(token)
    except discord.LoginFailure:
        print("  Login fehlgeschlagen. Token stimmt nicht - mit --setup neu eintragen.")
        return 3
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(argv if argv is not None else sys.argv[1:])
    if "--setup" in argv:
        return run_setup()
    if "--info" in argv:
        return run_info()
    if "--reset" in argv:
        return run_reset()
    if "--update" in argv:
        return run_update_check()
    if "--help" in argv or "-h" in argv:
        print(__doc__ or "")
        return 0
    # Logging in Datei + Konsole
    log_path = runtime_root() / "bot.log"
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    handlers = [logging.StreamHandler()]
    try:
        handlers.append(logging.FileHandler(str(log_path), encoding="utf-8"))
    except Exception:
        pass
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
    )
    return asyncio.run(_run())


if __name__ == "__main__":
    sys.exit(main())
