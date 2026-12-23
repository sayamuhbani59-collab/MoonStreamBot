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
    clipboard_mod,
    config,
    datei as datei_mod,
    dienst,
    eingabe,
    heartbeat,
    monitoring,
    moonlight_mod,
    pc_control,
    prozess,
    standort,
    streams,
    sysinfo,
    system_erweitert,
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
        await ia.response.send_message("Nur im eingerichteten Server verfuegbar.", ephemeral=True)
        return False
    # Multi-PC: wenn Command-Kanal gesetzt, nur dort reagieren (stille Ablehnung
    # sonst - der richtige PC-Bot antwortet; ephemeral weil der User sowieso
    # einen Hinweis sehen soll was los ist).
    cc = config.get_command_channel_id()
    if cc and ia.channel_id != cc:
        machine = config.get_machine_name()
        await ia.response.send_message(
            f"Dieser Bot ({machine}) hoert nur in <#{cc}>.",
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
            "Nur fuer Admins (Server-Rolle mit Administrator- oder Server-verwalten-Recht).",
            ephemeral=True,
        )
        return False
    return True


def _codeblock(text: str, lang: str = "") -> str:
    if len(text) > 1900:
        text = text[:1900] + "\n..."
    return f"```{lang}\n{text}\n```"


# ------------------------------- /stream -------------------------------------
stream_group = app_commands.Group(name="stream", description="Browser-Stream (Cloudflare)")


@stream_group.command(name="start", description="Startet den Browser-Stream und postet den Link.")
async def stream_start(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await ia.response.defer(thinking=True)
    if streams.is_running():
        await ia.followup.send("Stream laeuft bereits. **/stream status** zeigt den Link.")
        return

    def _starten_und_lesen() -> tuple[str | None, str]:
        streams.start_stream()
        return streams.read_current_link(timeout=90.0)

    link, voller_text = await asyncio.to_thread(_starten_und_lesen)
    if link:
        pw = ""
        for line in voller_text.splitlines():
            s = line.strip()
            if s.lower().startswith("passwort:"):
                pw = s.split(":", 1)[1].strip()
        parts = [f"**Stream laeuft.** Link: <{link}>"]
        if pw and pw.lower() not in {"kein passwort.", ""}:
            parts.append(f"Passwort: `{pw}`")
        await ia.followup.send("\n".join(parts))
    else:
        await ia.followup.send(
            "Stream wurde gestartet, aber nach 90 s kam noch kein Link. **/stream status** spaeter erneut pruefen."
        )


@stream_group.command(name="stop", description="Beendet den Browser-Stream.")
async def stream_stop(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await ia.response.defer(thinking=True)
    await asyncio.to_thread(streams.stop_stream)
    await ia.followup.send("Stream beendet.")


@stream_group.command(name="status", description="Zeigt den aktuellen Link und Status.")
async def stream_status(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    laeuft = await asyncio.to_thread(streams.is_running)
    txt = await asyncio.to_thread(streams.status_text)
    status = "laeuft" if laeuft else "aus"
    await ia.response.send_message(f"**Stream-Status:** {status}\n{_codeblock(txt)}", ephemeral=True)


fern_group = app_commands.Group(
    name="fernsteuerung",
    description="Maus/Tastatur-Durchgriff des Browser-Streams",
    parent=stream_group,
)


@fern_group.command(name="an", description="Fernsteuerung einschalten.")
async def fern_an(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await asyncio.to_thread(streams.start_remote_control)
    await ia.response.send_message("Fernsteuerung eingeschaltet.", ephemeral=True)


@fern_group.command(name="aus", description="Fernsteuerung ausschalten.")
async def fern_aus(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await asyncio.to_thread(streams.stop_remote_control)
    await ia.response.send_message("Fernsteuerung ausgeschaltet.", ephemeral=True)


# ------------------------------ /moonlight -----------------------------------
ml_group = app_commands.Group(name="moonlight", description="Moonlight / Sunshine")


@ml_group.command(name="sunshine_start", description="Startet den Sunshine-Host-Dienst.")
async def ml_sun_start(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    if not moonlight_mod.sunshine_installed():
        await ia.response.send_message(
            "Sunshine nicht installiert. **/moonlight host_paket** holt das Setup.", ephemeral=True
        )
        return
    if moonlight_mod.sunshine_running():
        await ia.response.send_message("Sunshine laeuft bereits.", ephemeral=True)
        return
    ok = await asyncio.to_thread(moonlight_mod.sunshine_start)
    await ia.response.send_message("Sunshine gestartet." if ok else "Konnte Sunshine nicht starten.")


@ml_group.command(name="sunshine_stop", description="Beendet Sunshine.")
async def ml_sun_stop(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    ok = await asyncio.to_thread(moonlight_mod.sunshine_stop)
    await ia.response.send_message("Sunshine beendet." if ok else "Sunshine lief nicht.")


@ml_group.command(name="sunshine_status", description="Status von Sunshine.")
async def ml_sun_status(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    inst = moonlight_mod.sunshine_installed()
    laeuft = moonlight_mod.sunshine_running()
    await ia.response.send_message(
        f"Sunshine installiert: {'ja' if inst else 'nein'} - laeuft: {'ja' if laeuft else 'nein'}",
        ephemeral=True,
    )


@ml_group.command(name="host_paket", description="Sendet das Host-PC-Setup (ZIP) im Chat.")
async def ml_host_paket(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    p = moonlight_mod.host_zip()
    if not p.exists():
        await ia.response.send_message("Host-PC-Setup.zip fehlt in der EXE.", ephemeral=True)
        return
    await ia.response.send_message(
        "Host-PC-Setup.zip - auf dem Host entpacken + Setup.bat starten.",
        file=discord.File(str(p)),
        ephemeral=True,
    )


@ml_group.command(name="steuer_paket", description="Sendet das Steuer-PC-Setup (ZIP) im Chat.")
async def ml_steuer_paket(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    p = moonlight_mod.steuer_zip()
    if not p.exists():
        await ia.response.send_message("Steuer-PC-Setup.zip fehlt in der EXE.", ephemeral=True)
        return
    await ia.response.send_message(
        "Steuer-PC-Setup.zip - entpacken + Setup.bat starten.",
        file=discord.File(str(p)),
        ephemeral=True,
    )


# ------------------------------- /standort -----------------------------------
@bot.tree.command(name="standort", description="Ermittelt den PC-Standort (Adresse + Google Maps).")
async def standort_cmd(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await ia.response.defer(thinking=True, ephemeral=True)
    erg = await asyncio.to_thread(standort.ermittle_standort, 180)
    if not erg:
        await ia.followup.send("Standort konnte nicht ermittelt werden.", ephemeral=True)
        return
    lines = [
        f"**PC:** {erg.get('pc')}",
        f"**Adresse:** {erg.get('adresse') or '(unbekannt)'}",
        f"**Stockwerk/Raum:** {erg.get('stockwerk') or '(nicht eingetragen)'}",
        f"**Koordinaten:** {erg.get('lat')}, {erg.get('lon')}",
        f"**Genauigkeit:** +- {erg.get('genauigkeit') or '?'} m",
        f"**Quelle:** {erg.get('quelle')}",
    ]
    if erg.get("maps"):
        lines.append(f"**Google Maps:** <{erg['maps']}>")
    await ia.followup.send("\n".join(lines), ephemeral=True)


# ---------------------------- /ueberwachung ----------------------------------
mon_group = app_commands.Group(name="ueberwachung", description="PC-Live-Ueberwachung und Alarme")


@mon_group.command(name="panel", description="Startet ein Live-Panel, das sich automatisch aktualisiert.")
@app_commands.describe(sekunden="Update-Intervall (10-300 s, Standard 30).")
async def mon_panel(ia: discord.Interaction, sekunden: int = 30) -> None:
    if not await _nur_admin(ia):
        return
    sekunden = max(10, min(300, sekunden))
    await ia.response.send_message(f"Live-Panel gestartet (Update alle {sekunden} s).", ephemeral=True)
    await monitoring.start_panel(ia, intervall_sek=sekunden)


@mon_group.command(name="stopp", description="Stoppt das Live-Panel.")
async def mon_stopp(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    ok = await monitoring.stop_panel()
    await ia.response.send_message("Panel gestoppt." if ok else "Kein Panel aktiv.", ephemeral=True)


@mon_group.command(name="alarme_setzen", description="Schwellwerte fuer CPU/RAM/Disk in % (0 = aus).")
@app_commands.describe(
    cpu="CPU-%-Schwelle (0 = aus)",
    ram="RAM-%-Schwelle (0 = aus)",
    disk="Disk-%-Schwelle (0 = aus)",
    kanal="Kanal fuer Warnungen (leer = aktueller Kanal)",
)
async def mon_alarme_setzen(
    ia: discord.Interaction,
    cpu: int = 0,
    ram: int = 0,
    disk: int = 0,
    kanal: discord.TextChannel | None = None,
) -> None:
    if not await _nur_admin(ia):
        return
    schw = monitoring.AlarmSchwellen.laden()
    schw.cpu = cpu if cpu > 0 else None
    schw.ram = ram if ram > 0 else None
    schw.disk = disk if disk > 0 else None
    schw.kanal_id = (kanal.id if kanal else (ia.channel_id or 0)) or schw.kanal_id
    schw.speichern()
    await ia.response.send_message(
        f"Alarme gesetzt: CPU={schw.cpu}  RAM={schw.ram}  Disk={schw.disk}  "
        f"Kanal=<#{schw.kanal_id}>",
        ephemeral=True,
    )


@mon_group.command(name="alarme_aus", description="Deaktiviert alle Alarme.")
async def mon_alarme_aus(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    schw = monitoring.AlarmSchwellen(cpu=None, ram=None, disk=None, kanal_id=None)
    schw.speichern()
    await ia.response.send_message("Alarme deaktiviert.", ephemeral=True)


@mon_group.command(name="alarme_status", description="Zeigt die aktuellen Alarmschwellen.")
async def mon_alarme_status(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    schw = monitoring.AlarmSchwellen.laden()
    msg = (
        f"**Alarme**\n"
        f"CPU: {schw.cpu or 'aus'}\nRAM: {schw.ram or 'aus'}\nDisk: {schw.disk or 'aus'}\n"
        f"Kanal: {'<#' + str(schw.kanal_id) + '>' if schw.kanal_id else '(kein Kanal)'}\n"
        f"Cooldown: {schw.cooldown_sek} s"
    )
    await ia.response.send_message(msg, ephemeral=True)


# ------------------------------- /system -------------------------------------
sys_group = app_commands.Group(name="system", description="PC-Infos (Hardware, Netzwerk, Temperaturen)")


@sys_group.command(name="info", description="Hostname, OS, CPU-Modell, RAM, Uptime.")
async def sys_info(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    info = await asyncio.to_thread(sysinfo.basis_info)
    msg = (
        f"**PC:** {info['hostname']} - Benutzer: {info['benutzer']}\n"
        f"**OS:** {info['os']}\n"
        f"**CPU:** {info['cpu_modell']} - {info['cpu_kerne_logisch']} log./{info['cpu_kerne_physisch']} phys. Kerne  "
        f"@ {info['cpu_frequenz_mhz']:.0f} MHz, Auslastung {info['cpu_prozent']:.0f} %\n"
        f"**RAM:** {info['ram_benutzt_gb']:.1f} / {info['ram_gesamt_gb']:.1f} GB  ({info['ram_prozent']:.0f} %)\n"
        f"**Swap:** {info['swap_prozent']:.0f} % von {info['swap_gesamt_gb']:.1f} GB\n"
        f"**Hochgefahren:** {info['boot_zeit']}  -  laeuft {info['laufzeit']}"
    )
    await ia.response.send_message(msg, ephemeral=True)


@sys_group.command(name="festplatten", description="Belegung aller Laufwerke.")
async def sys_festplatten(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    disks = await asyncio.to_thread(sysinfo.festplatten)
    if not disks:
        await ia.response.send_message("Keine Laufwerke gefunden.", ephemeral=True)
        return
    lines = [
        f"`{d['laufwerk']:<4}` **{d['prozent']:.0f} %** - frei {d['frei_gb']:.1f} / {d['gesamt_gb']:.1f} GB  ({d['fs']})"
        for d in disks
    ]
    await ia.response.send_message("\n".join(lines), ephemeral=True)


@sys_group.command(name="netzwerk", description="Alle Netzwerk-Interfaces.")
async def sys_netzwerk(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    liste = await asyncio.to_thread(sysinfo.netzwerk_interfaces)
    ext = await asyncio.to_thread(sysinfo.oeffentliche_ip)
    rows = []
    for n in liste:
        state = "UP" if n["oben"] else "down"
        rows.append(f"**{n['name']}** ({state})  v4=`{n['ip4'] or '-'}`  mac=`{n['mac'] or '-'}`  RX {n['rx_mb']} MB / TX {n['tx_mb']} MB")
    rows.append(f"\n**Oeffentliche IP:** `{ext}`")
    await ia.response.send_message("\n".join(rows)[:1900], ephemeral=True)


@sys_group.command(name="gpu", description="GPU-Infos (NVIDIA mit Auslastung, sonst nur Name).")
async def sys_gpu(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    gpus = await asyncio.to_thread(sysinfo.gpu_info)
    if not gpus:
        await ia.response.send_message("Keine GPU gefunden.", ephemeral=True)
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


@sys_group.command(name="temperaturen", description="CPU-/Mainboard-Temperaturen (wenn Sensoren verfuegbar).")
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
            "Keine Temperaturen verfuegbar (OpenHardwareMonitor installieren fuer genauere Werte).",
            ephemeral=True,
        )
        return
    await ia.response.send_message(" - ".join(teile) + f" ({', '.join(t['quellen'])})", ephemeral=True)


@sys_group.command(name="akku", description="Akku-Status (nur bei Laptops).")
async def sys_akku(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    a = await asyncio.to_thread(sysinfo.akku)
    if not a:
        await ia.response.send_message("Kein Akku gefunden (Desktop-PC).", ephemeral=True)
        return
    rest = f", Restzeit ~{a['restzeit_minuten']} min" if a["restzeit_minuten"] else ""
    await ia.response.send_message(
        f"Akku: **{a['prozent']:.0f} %**{'  (am Strom)' if a['am_strom'] else ''}{rest}", ephemeral=True
    )


@sys_group.command(name="usb", description="Angeschlossene USB-Geraete.")
async def sys_usb(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    liste = await asyncio.to_thread(sysinfo.usb_geraete)
    text = "\n".join(f"- {x}" for x in liste) or "(keine)"
    await ia.response.send_message(_codeblock(text), ephemeral=True)


@sys_group.command(name="fenster", description="Liste offener Fenster.")
async def sys_fenster(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    liste = await asyncio.to_thread(sysinfo.offene_fenster, 30)
    text = "\n".join(f"[{w['pid']}] {w['titel']}" for w in liste) or "(keine)"
    await ia.response.send_message(_codeblock(text), ephemeral=True)


@sys_group.command(name="aktives_fenster", description="Aktuell im Vordergrund.")
async def sys_aktiv(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    a = await asyncio.to_thread(sysinfo.aktives_fenster)
    await ia.response.send_message(
        f"**{a['titel']}**  (Prozess `{a['prozess']}` PID {a['pid']})", ephemeral=True
    )


@sys_group.command(name="eingeloggt", description="Aktuell eingeloggte Benutzer.")
async def sys_login(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    liste = await asyncio.to_thread(sysinfo.eingeloggte_user)
    await ia.response.send_message(_codeblock("\n".join(liste) or "(niemand)"), ephemeral=True)


@sys_group.command(name="wlan_passwoerter", description="Zeigt gespeicherte WLAN-Profile + Passwoerter dieses PCs.")
async def sys_wlan(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await ia.response.defer(thinking=True, ephemeral=True)
    liste = await asyncio.to_thread(system_erweitert.wlan_passwoerter)
    if not liste:
        await ia.followup.send("Keine WLAN-Profile gefunden.", ephemeral=True)
        return
    lines = []
    for w in liste:
        pw = w["passwort"] or "(kein Key)"
        lines.append(f"{w['name']:<32}  {w.get('auth', ''):<20}  {pw}")
    await ia.followup.send(_codeblock("\n".join(lines)), ephemeral=True)


@sys_group.command(name="installierte_programme", description="Liste installierter Programme (max 60).")
async def sys_progs(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    await ia.response.defer(thinking=True, ephemeral=True)
    lst = await asyncio.to_thread(system_erweitert.installierte_programme, 60)
    if not lst:
        await ia.followup.send("Keine Programme gefunden.", ephemeral=True)
        return
    lines = [f"{p['name']}  {p['version']}  ({p['publisher']})" for p in lst]
    await ia.followup.send(_codeblock("\n".join(lines)), ephemeral=True)


@sys_group.command(name="verbindungen", description="Aktive Netzwerk-Verbindungen (TCP/UDP).")
async def sys_conn(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    liste = await asyncio.to_thread(system_erweitert.netzwerk_verbindungen, 40)
    if not liste:
        await ia.response.send_message("Keine Verbindungen lesbar.", ephemeral=True)
        return
    lines = [f"{c['typ']:<4} {c['status']:<12} {c['lokal']:<22} -> {c['entfernt']:<22} {c['prozess']}" for c in liste]
    await ia.response.send_message(_codeblock("\n".join(lines)), ephemeral=True)


@sys_group.command(name="cpu_pro_kern", description="Auslastung pro CPU-Kern.")
async def sys_cpk(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    werte = await asyncio.to_thread(system_erweitert.cpu_pro_kern)
    lines = [f"Kern {i:>2}: {v:5.1f} %  {'#' * int(v / 5)}" for i, v in enumerate(werte)]
    await ia.response.send_message(_codeblock("\n".join(lines)), ephemeral=True)


# ------------------------------- /prozess ------------------------------------
proz_group = app_commands.Group(name="prozess", description="Prozesse auflisten, suchen, beenden, starten")


@proz_group.command(name="top", description="Top-Prozesse nach CPU oder RAM.")
@app_commands.describe(sortiere="cpu oder ram", anzahl="wie viele (1-25)")
@app_commands.choices(sortiere=[
    app_commands.Choice(name="CPU", value="cpu"),
    app_commands.Choice(name="RAM", value="ram"),
])
async def proz_top(ia: discord.Interaction, sortiere: app_commands.Choice[str], anzahl: int = 10) -> None:
    if not await _nur_in_guild(ia):
        return
    await ia.response.defer(thinking=True, ephemeral=True)
    anzahl = max(1, min(25, anzahl))
    rows = await asyncio.to_thread(prozess.top_prozesse, sortiere.value, anzahl)
    header = f"{'PID':>6}  {'CPU%':>5}  {'RAM MB':>8}  Name"
    lines = [header, "-" * len(header)]
    for r in rows:
        lines.append(f"{r['pid']:>6}  {r['cpu']:>5.1f}  {r['ram_mb']:>8.1f}  {r['name']}")
    await ia.followup.send(_codeblock("\n".join(lines)), ephemeral=True)


@proz_group.command(name="suchen", description="Prozesse mit Namen suchen.")
async def proz_suchen(ia: discord.Interaction, begriff: str) -> None:
    if not await _nur_in_guild(ia):
        return
    treffer = await asyncio.to_thread(prozess.suchen, begriff)
    if not treffer:
        await ia.response.send_message(f"Keine Prozesse mit '{begriff}' gefunden.", ephemeral=True)
        return
    lines = [f"{r['pid']:>6}  {r['name']}  ({r['user']})" for r in treffer[:30]]
    await ia.response.send_message(_codeblock("\n".join(lines)), ephemeral=True)


@proz_group.command(name="beenden", description="Beendet einen Prozess per PID.")
@app_commands.describe(pid="Prozess-ID", force="true = sofort killen")
async def proz_beenden(ia: discord.Interaction, pid: int, force: bool = False) -> None:
    if not await _nur_admin(ia):
        return
    ok, msg = await asyncio.to_thread(prozess.beenden, pid, force)
    await ia.response.send_message(msg, ephemeral=True)


@proz_group.command(name="starten", description="Startet ein Programm am Pfad.")
async def proz_starten(ia: discord.Interaction, pfad: str, argumente: str = "") -> None:
    if not await _nur_admin(ia):
        return
    ok, msg = await asyncio.to_thread(prozess.starten, pfad, argumente)
    await ia.response.send_message(msg, ephemeral=True)


# ------------------------------- /dienst -------------------------------------
dienst_group = app_commands.Group(name="dienst", description="Windows-Dienste (Services)")


@dienst_group.command(name="status", description="Status eines Dienstes.")
async def dienst_status(ia: discord.Interaction, name: str) -> None:
    if not await _nur_in_guild(ia):
        return
    d = await asyncio.to_thread(dienst.status, name)
    if not d:
        await ia.response.send_message(f"Dienst '{name}' nicht gefunden.", ephemeral=True)
        return
    await ia.response.send_message(
        f"**{d.get('DisplayName') or d.get('Name')}** ({d.get('Name')})\n"
        f"Status: {d.get('Status')} - StartType: {d.get('StartType')}",
        ephemeral=True,
    )


@dienst_group.command(name="start", description="Startet einen Dienst.")
async def dienst_start_cmd(ia: discord.Interaction, name: str) -> None:
    if not await _nur_admin(ia):
        return
    ok, msg = await asyncio.to_thread(dienst.start, name)
    await ia.response.send_message(msg, ephemeral=True)


@dienst_group.command(name="stop", description="Stoppt einen Dienst.")
async def dienst_stop_cmd(ia: discord.Interaction, name: str) -> None:
    if not await _nur_admin(ia):
        return
    ok, msg = await asyncio.to_thread(dienst.stop, name)
    await ia.response.send_message(msg, ephemeral=True)


@dienst_group.command(name="liste", description="Alle laufenden Dienste.")
async def dienst_liste(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    lst = await asyncio.to_thread(dienst.liste_laufend, 30)
    text = "\n".join(f"{d.get('Name')} - {d.get('DisplayName')}" for d in lst) or "(keine)"
    await ia.response.send_message(_codeblock(text), ephemeral=True)


# -------------------------------- /datei -------------------------------------
datei_group = app_commands.Group(name="datei", description="Datei-Browser")


@datei_group.command(name="ordner", description="Inhalt eines Ordners listen.")
async def datei_ordner(ia: discord.Interaction, pfad: str) -> None:
    if not await _nur_admin(ia):
        return
    try:
        liste = await asyncio.to_thread(datei_mod.ordner, pfad, 60)
    except Exception as exc:
        await ia.response.send_message(f"Fehler: {exc}", ephemeral=True)
        return
    lines = []
    for e in liste:
        when = _dt.datetime.fromtimestamp(e["geaendert"]).strftime("%d.%m.%y %H:%M")
        size = f"{e['groesse_mb']:>8.2f} MB" if e["groesse_mb"] is not None else "       <DIR>"
        lines.append(f"{size}  {when}  {e['name']}")
    await ia.response.send_message(_codeblock("\n".join(lines)), ephemeral=True)


@datei_group.command(name="herunterladen", description="Datei vom PC in Discord hochladen.")
async def datei_herunterladen(ia: discord.Interaction, pfad: str) -> None:
    if not await _nur_admin(ia):
        return
    try:
        p = await asyncio.to_thread(datei_mod.datei, pfad)
        max_mb = 10
        if p.stat().st_size > max_mb * 1024 * 1024:
            await ia.response.send_message(
                f"Datei > {max_mb} MB - Discord-Standard-Limit. Teile die Datei, zippe sie oder nutze Nitro.",
                ephemeral=True,
            )
            return
        await ia.response.send_message(file=discord.File(str(p)), ephemeral=True)
    except Exception as exc:
        await ia.response.send_message(f"Fehler: {exc}", ephemeral=True)


@datei_group.command(name="groesse", description="Groesse eines Ordners berechnen.")
async def datei_groesse(ia: discord.Interaction, pfad: str) -> None:
    if not await _nur_admin(ia):
        return
    await ia.response.defer(thinking=True, ephemeral=True)
    try:
        g = await asyncio.to_thread(datei_mod.groesse, pfad)
    except Exception as exc:
        await ia.followup.send(f"Fehler: {exc}", ephemeral=True)
        return
    await ia.followup.send(
        f"**{g['pfad']}**\nGroesse: {g['groesse_mb']} MB - Dateien: {g['dateien']} - Ordner: {g['ordner']}",
        ephemeral=True,
    )


# ---------------------------------- /pc --------------------------------------
pc_group = app_commands.Group(name="pc", description="Allgemeine PC-Steuerung")


@pc_group.command(name="info", description="Kompakte Info: Hostname, IP, CPU/RAM-Auslastung.")
async def pc_info_cmd(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    info = await asyncio.to_thread(pc_control.pc_info)
    msg = (
        f"**PC:** {info['name']}  Benutzer: {info['benutzer']}\n"
        f"**OS:** {info['os']}\n"
        f"**IP (LAN):** {info['ip_lokal']}\n"
        f"**CPU:** {info['cpu_prozent']} %  RAM: {info['ram_prozent']} %\n"
        f"**Hochgefahren:** {info['hochgefahren']}"
    )
    await ia.response.send_message(msg, ephemeral=True)


@pc_group.command(name="screenshot", description="Screenshot aller Monitore.")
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
        await ia.followup.send(f"Screenshot fehlgeschlagen: {exc}", ephemeral=True)
    finally:
        try:
            target.unlink(missing_ok=True)
        except Exception:
            pass


@pc_group.command(name="herunterfahren", description="PC in <sek> Sekunden herunterfahren.")
async def pc_shutdown(ia: discord.Interaction, sek: int = 30) -> None:
    if not await _nur_admin(ia):
        return
    sek = max(0, min(600, sek))
    await asyncio.to_thread(pc_control.shutdown, sek)
    await ia.response.send_message(f"PC faehrt in {sek} s herunter. Abbruch: **/pc abbrechen**.", ephemeral=True)


@pc_group.command(name="neustart", description="PC in <sek> Sekunden neu starten.")
async def pc_reboot(ia: discord.Interaction, sek: int = 30) -> None:
    if not await _nur_admin(ia):
        return
    sek = max(0, min(600, sek))
    await asyncio.to_thread(pc_control.reboot, sek)
    await ia.response.send_message(f"PC startet in {sek} s neu. Abbruch: **/pc abbrechen**.", ephemeral=True)


@pc_group.command(name="abbrechen", description="Geplanten Shutdown/Reboot abbrechen.")
async def pc_abort(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await asyncio.to_thread(pc_control.abort_shutdown)
    await ia.response.send_message("Abgebrochen.", ephemeral=True)


@pc_group.command(name="sperren", description="PC sperren.")
async def pc_lock(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await asyncio.to_thread(pc_control.lock)
    await ia.response.send_message("Gesperrt.", ephemeral=True)


@pc_group.command(name="clipboard_lesen", description="Liest den Zwischenablage-Text.")
async def pc_clip_r(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    try:
        txt = await asyncio.to_thread(clipboard_mod.lesen)
    except Exception as exc:
        await ia.response.send_message(f"Fehler: {exc}", ephemeral=True)
        return
    await ia.response.send_message(_codeblock(txt) if txt else "(leer)", ephemeral=True)


@pc_group.command(name="clipboard_schreiben", description="Setzt den Zwischenablage-Text.")
async def pc_clip_w(ia: discord.Interaction, text: str) -> None:
    if not await _nur_admin(ia):
        return
    try:
        await asyncio.to_thread(clipboard_mod.schreiben, text)
    except Exception as exc:
        await ia.response.send_message(f"Fehler: {exc}", ephemeral=True)
        return
    await ia.response.send_message("In Zwischenablage gelegt.", ephemeral=True)


@pc_group.command(name="benachrichtigung", description="Zeigt eine Windows-Benachrichtigung auf dem PC.")
async def pc_benachrichtigung(ia: discord.Interaction, titel: str, text: str) -> None:
    if not await _nur_admin(ia):
        return
    await asyncio.to_thread(toast.toast, titel, text)
    await ia.response.send_message("Benachrichtigung ausgeloest.", ephemeral=True)


@pc_group.command(name="sprechen", description="Laesst den PC via TTS einen Text vorlesen.")
async def pc_sprechen(ia: discord.Interaction, text: str, geschwindigkeit: int = 0) -> None:
    if not await _nur_admin(ia):
        return
    await asyncio.to_thread(toast.sprich, text, geschwindigkeit)
    await ia.response.send_message("Wird gesprochen.", ephemeral=True)


@pc_group.command(name="tippen", description="Tippt Text auf dem PC (Keyboard-Simulation).")
async def pc_tippen(ia: discord.Interaction, text: str, verzoegerung_ms: int = 5) -> None:
    if not await _nur_admin(ia):
        return
    await asyncio.to_thread(eingabe.tippen, text, verzoegerung_ms)
    await ia.response.send_message(f"Getippt: {len(text)} Zeichen.", ephemeral=True)


@pc_group.command(name="tastenkombi", description="Tastenkombination druecken, z.B. 'ctrl+c', 'alt+tab', 'win+r'.")
async def pc_kombi(ia: discord.Interaction, keys: str) -> None:
    if not await _nur_admin(ia):
        return
    try:
        await asyncio.to_thread(eingabe.tastenkombi, keys)
    except Exception as exc:
        await ia.response.send_message(f"Fehler: {exc}", ephemeral=True)
        return
    await ia.response.send_message(f"`{keys}` gedrueckt.", ephemeral=True)


@pc_group.command(name="maus_klick", description="Maus-Klick an Position (ohne x/y = aktuelle Position).")
@app_commands.choices(taste=[
    app_commands.Choice(name="links", value="links"),
    app_commands.Choice(name="rechts", value="rechts"),
    app_commands.Choice(name="mitte", value="mitte"),
])
async def pc_maus_klick(ia: discord.Interaction,
                        taste: app_commands.Choice[str] | None = None,
                        x: int | None = None, y: int | None = None,
                        doppelt: bool = False) -> None:
    if not await _nur_admin(ia):
        return
    if x is not None and y is not None:
        await asyncio.to_thread(eingabe.maus_bewegen, x, y)
    btn = taste.value if taste else "links"
    await asyncio.to_thread(eingabe.maus_klick, btn, doppelt)
    pos = await asyncio.to_thread(eingabe.maus_position)
    await ia.response.send_message(f"Klick ({btn}{', doppelt' if doppelt else ''}) bei {pos}.", ephemeral=True)


@pc_group.command(name="maus_scroll", description="Mausrad scrollen (positiv = hoch, negativ = runter).")
async def pc_maus_scroll(ia: discord.Interaction, einheiten: int = 120) -> None:
    if not await _nur_admin(ia):
        return
    await asyncio.to_thread(eingabe.maus_scroll, einheiten)
    await ia.response.send_message(f"Gescrollt: {einheiten}.", ephemeral=True)


@pc_group.command(name="lautstaerke", description="Setzt die Master-Lautstaerke in Prozent (0-100).")
async def pc_lautstaerke(ia: discord.Interaction, prozent: int) -> None:
    if not await _nur_admin(ia):
        return
    try:
        await asyncio.to_thread(eingabe.lautstaerke_setzen, prozent)
    except Exception as exc:
        await ia.response.send_message(f"Fehler: {exc}", ephemeral=True)
        return
    ist = await asyncio.to_thread(eingabe.lautstaerke_lesen)
    await ia.response.send_message(f"Lautstaerke: **{ist} %**.", ephemeral=True)


@pc_group.command(name="stumm", description="Audio stummschalten / wieder einschalten.")
async def pc_stumm(ia: discord.Interaction, an: bool) -> None:
    if not await _nur_admin(ia):
        return
    try:
        await asyncio.to_thread(eingabe.stumm_setzen, an)
    except Exception as exc:
        await ia.response.send_message(f"Fehler: {exc}", ephemeral=True)
        return
    await ia.response.send_message(f"Stumm: {'an' if an else 'aus'}.", ephemeral=True)


@pc_group.command(name="wallpaper", description="Setzt das Desktop-Hintergrundbild.")
async def pc_wallpaper(ia: discord.Interaction, pfad: str) -> None:
    if not await _nur_admin(ia):
        return
    try:
        ok = await asyncio.to_thread(eingabe.wallpaper_setzen, pfad)
    except Exception as exc:
        await ia.response.send_message(f"Fehler: {exc}", ephemeral=True)
        return
    await ia.response.send_message("Wallpaper gesetzt." if ok else "Konnte nicht gesetzt werden.", ephemeral=True)


@pc_group.command(name="bildschirm_aus", description="Schaltet den Monitor aus (Energiesparen).")
async def pc_bs_aus(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await asyncio.to_thread(eingabe.bildschirm_aus)
    await ia.response.send_message("Monitor aus.", ephemeral=True)


@pc_group.command(name="bildschirm_an", description="Weckt den Monitor.")
async def pc_bs_an(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await asyncio.to_thread(eingabe.bildschirm_an)
    await ia.response.send_message("Monitor an.", ephemeral=True)


@pc_group.command(name="datei_hochladen", description="Laedt eine Datei aus Discord auf den PC.")
async def pc_datei_hochladen(ia: discord.Interaction, anhang: discord.Attachment, ziel_ordner: str = "") -> None:
    if not await _nur_admin(ia):
        return
    import os
    from pathlib import Path as _P

    await ia.response.defer(ephemeral=True, thinking=True)
    if ziel_ordner.strip():
        base = _P(os.path.expandvars(os.path.expanduser(ziel_ordner))).resolve()
    else:
        base = _P(os.path.expandvars("%USERPROFILE%")) / "Downloads"
    base.mkdir(parents=True, exist_ok=True)
    ziel = base / anhang.filename
    try:
        await anhang.save(ziel)
    except Exception as exc:
        await ia.followup.send(f"Fehler: {exc}", ephemeral=True)
        return
    await ia.followup.send(f"Gespeichert: `{ziel}` ({anhang.size} Bytes).", ephemeral=True)


# -------------------------------- /update ------------------------------------
update_group = app_commands.Group(name="update", description="Auto-Update via GitHub")


@update_group.command(name="pruefen", description="Prueft auf eine neue Version (ohne zu installieren).")
async def upd_pruefen(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await ia.response.defer(thinking=True, ephemeral=True)
    info = await asyncio.to_thread(updater.pruefe_neues_release)
    if info is None:
        await ia.followup.send(f"Aktuell ist Version **{__version__}**. Keine neuere verfuegbar.", ephemeral=True)
        return
    notes = (info.get("notes") or "")[:900]
    await ia.followup.send(
        f"Neue Version **{info['version']}** verfuegbar (aktuell {__version__}).\n"
        f"Mit **/update jetzt** einspielen.\n\n{_codeblock(notes) if notes else ''}",
        ephemeral=True,
    )


@update_group.command(name="jetzt", description="Spielt sofort die neueste Version ein (Bot startet neu).")
async def upd_jetzt(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    if not updater.ist_gepackt():
        await ia.response.send_message("Auto-Update nur in der gepackten EXE moeglich.", ephemeral=True)
        return
    await ia.response.send_message("Update wird eingespielt - Bot startet gleich neu ...", ephemeral=True)
    ok, msg = await asyncio.to_thread(updater.auto_update_versuchen)
    # Wenn ok, erreichen wir diese Zeile ohnehin nicht (os._exit im Updater).
    if not ok:
        try:
            await ia.followup.send(msg, ephemeral=True)
        except Exception:
            pass


@update_group.command(name="auto", description="Auto-Install bei neuem Release an/aus.")
async def upd_auto(ia: discord.Interaction, an: bool) -> None:
    if not await _nur_admin(ia):
        return
    config.set_update_auto_install(an)
    await ia.response.send_message(f"Auto-Install: {'an' if an else 'aus'}.", ephemeral=True)


@update_group.command(name="kanal", description="Kanal fuer Update-Nachrichten festlegen.")
async def upd_kanal(ia: discord.Interaction, kanal: discord.TextChannel | None = None) -> None:
    if not await _nur_admin(ia):
        return
    config.set_update_kanal(kanal.id if kanal else None)
    await ia.response.send_message(
        f"Update-Kanal: {'<#' + str(kanal.id) + '>' if kanal else '(Standardkanal)'}", ephemeral=True
    )


@update_group.command(name="repo", description="GitHub-Repo fuer Auto-Update setzen (owner/name).")
async def upd_repo(ia: discord.Interaction, repo: str) -> None:
    if not await _nur_admin(ia):
        return
    config.set_update_repo(repo)
    await ia.response.send_message(f"Update-Repo gesetzt: `{repo}`", ephemeral=True)


# ------------------------------- /aufnehmen ----------------------------------
rec_group = app_commands.Group(name="aufnehmen", description="Medien-Capture: Mikro, Webcam, Screen")


@rec_group.command(name="mikrofon", description="Nimmt Mikrofon fuer N Sekunden auf und postet die WAV.")
@app_commands.describe(sekunden="1-60", geraet="Geraete-Index (siehe /aufnehmen mikrofon_liste), leer = Standard")
async def rec_mic(ia: discord.Interaction, sekunden: float = 5.0, geraet: int | None = None) -> None:
    if not await _nur_admin(ia):
        return
    await ia.response.defer(thinking=True, ephemeral=True)
    try:
        wav = await asyncio.to_thread(aufnahme.mikrofon_aufnehmen, sekunden, geraet)
    except Exception as exc:
        await ia.followup.send(f"Aufnahme fehlgeschlagen: {exc}", ephemeral=True)
        return
    try:
        await ia.followup.send(file=discord.File(str(wav)), ephemeral=True)
    finally:
        try:
            wav.unlink(missing_ok=True)
        except Exception:
            pass


@rec_group.command(name="mikrofon_liste", description="Zeigt alle Mikrofone/Eingabegeraete.")
async def rec_mic_list(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    liste = await asyncio.to_thread(aufnahme.mikrofon_liste)
    if not liste:
        await ia.response.send_message("Keine Eingabegeraete gefunden.", ephemeral=True)
        return
    lines = [f"{d['id']:>3}: {d['name']} ({d['channels']} Kanaele)" for d in liste]
    await ia.response.send_message(_codeblock("\n".join(lines)), ephemeral=True)


@rec_group.command(name="webcam", description="Macht ein Foto mit der Webcam.")
async def rec_cam(ia: discord.Interaction, kamera: int = 0) -> None:
    if not await _nur_admin(ia):
        return
    await ia.response.defer(thinking=True, ephemeral=True)
    try:
        jpg = await asyncio.to_thread(aufnahme.webcam_foto, kamera)
    except Exception as exc:
        await ia.followup.send(f"Webcam-Fehler: {exc}", ephemeral=True)
        return
    try:
        await ia.followup.send(file=discord.File(str(jpg)), ephemeral=True)
    finally:
        try:
            jpg.unlink(missing_ok=True)
        except Exception:
            pass


@rec_group.command(name="bildschirm_gif", description="Nimmt den Bildschirm als animiertes GIF auf.")
@app_commands.describe(sekunden="1-30", fps="1-15", monitor="1,2,... (leer = alle zusammen)")
async def rec_scr_gif(ia: discord.Interaction, sekunden: float = 5.0, fps: int = 5, monitor: int | None = None) -> None:
    if not await _nur_admin(ia):
        return
    await ia.response.defer(thinking=True, ephemeral=True)
    try:
        gif = await asyncio.to_thread(aufnahme.screen_gif, sekunden, fps, monitor, 960)
    except Exception as exc:
        await ia.followup.send(f"Aufnahme-Fehler: {exc}", ephemeral=True)
        return
    try:
        if gif.stat().st_size > 10 * 1024 * 1024:
            await ia.followup.send(
                f"GIF ist zu gross fuer Discord ({gif.stat().st_size // 1024 // 1024} MB). "
                "Weniger Sekunden/FPS waehlen.", ephemeral=True)
        else:
            await ia.followup.send(file=discord.File(str(gif)), ephemeral=True)
    finally:
        try:
            gif.unlink(missing_ok=True)
        except Exception:
            pass


@rec_group.command(name="bildschirm_foto", description="Einzelner Screenshot (alle Monitore oder nur einer).")
async def rec_scr_png(ia: discord.Interaction, monitor: int | None = None) -> None:
    if not await _nur_admin(ia):
        return
    await ia.response.defer(ephemeral=True, thinking=True)
    try:
        png = await asyncio.to_thread(aufnahme.screen_png, monitor)
    except Exception as exc:
        await ia.followup.send(f"Fehler: {exc}", ephemeral=True)
        return
    try:
        await ia.followup.send(file=discord.File(str(png)), ephemeral=True)
    finally:
        try:
            png.unlink(missing_ok=True)
        except Exception:
            pass


@rec_group.command(name="monitore", description="Wie viele Monitore sind angeschlossen?")
async def rec_mon_count(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    n = await asyncio.to_thread(aufnahme.monitor_anzahl)
    await ia.response.send_message(f"Angeschlossen: {n} Monitor(e).", ephemeral=True)


# --------------------------------- /apps -------------------------------------
apps_group = app_commands.Group(name="apps", description="Fenster/Apps schliessen, minimieren, deinstallieren")


@apps_group.command(name="minimieren_alle", description="Minimiert alle Fenster (Win+D).")
async def apps_min(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await asyncio.to_thread(apps_mod.alle_minimieren)
    await ia.response.send_message("Alle minimiert.", ephemeral=True)


@apps_group.command(name="wiederherstellen", description="Macht 'alle minimieren' rueckgaengig.")
async def apps_restore(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await asyncio.to_thread(apps_mod.alle_wiederherstellen)
    await ia.response.send_message("Fenster wiederhergestellt.", ephemeral=True)


@apps_group.command(name="schliessen_titel", description="Schliesst Fenster, deren Titel diesen Text enthaelt.")
async def apps_close_title(ia: discord.Interaction, titel: str) -> None:
    if not await _nur_admin(ia):
        return
    treffer = await asyncio.to_thread(apps_mod.schliessen_nach_titel, titel)
    if not treffer:
        await ia.response.send_message(f"Kein Fenster mit '{titel}'.", ephemeral=True)
        return
    lines = [f"{'OK' if t['ok'] else 'FAIL'}  [{t['pid']}] {t['titel']}" for t in treffer]
    await ia.response.send_message(_codeblock("\n".join(lines)), ephemeral=True)


@apps_group.command(name="schliessen_pid", description="Schliesst alle Fenster eines Prozesses (graceful).")
async def apps_close_pid(ia: discord.Interaction, pid: int) -> None:
    if not await _nur_admin(ia):
        return
    anz, name = await asyncio.to_thread(apps_mod.schliessen_pid, pid)
    await ia.response.send_message(
        f"{anz} Fenster von '{name}' (PID {pid}) geschlossen." if anz else f"PID {pid} hat kein sichtbares Fenster.",
        ephemeral=True,
    )


@apps_group.command(name="alle_schliessen", description="Schliesst ALLE sichtbaren Fenster (Explorer bleibt).")
async def apps_close_all(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    liste = await asyncio.to_thread(apps_mod.alle_sichtbaren_schliessen, True)
    if not liste:
        await ia.response.send_message("Nichts zu schliessen.", ephemeral=True)
        return
    ok = sum(1 for t in liste if t["ok"])
    await ia.response.send_message(
        f"{ok}/{len(liste)} Fenster geschlossen "
        f"(ignoriert: Explorer, Taskleiste, eigener Bot).",
        ephemeral=True,
    )


@apps_group.command(name="deinstallieren", description="Deinstalliert ein Programm (per winget, Fallback Registry).")
@app_commands.describe(name_oder_id="Anzeigename oder winget-ID, z.B. 'VLC' oder 'VideoLAN.VLC'")
async def apps_uninstall(ia: discord.Interaction, name_oder_id: str) -> None:
    if not await _nur_admin(ia):
        return
    await ia.response.defer(thinking=True, ephemeral=True)
    ok, msg = await asyncio.to_thread(apps_mod.deinstallieren, name_oder_id)
    await ia.followup.send(("OK: " if ok else "Fehler: ") + msg, ephemeral=True)


# ---------------------------------- /bot -------------------------------------
bot_group = app_commands.Group(name="bot", description="Bot selbst: Version, Neustart, Log")


@bot_group.command(name="version", description="Zeigt die Bot-Version.")
async def bot_version(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    await ia.response.send_message(f"MoonStreamBot **v{__version__}**", ephemeral=True)


@bot_group.command(name="neustart", description="Startet den Bot neu (Prozess wird ersetzt).")
async def bot_restart(ia: discord.Interaction) -> None:
    if not await _nur_admin(ia):
        return
    await ia.response.send_message("Neustart wird eingeleitet ...", ephemeral=True)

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
        await ia.followup.send("(Dev-Modus) Neustart nur in gepackter EXE.", ephemeral=True)


@bot_group.command(name="log", description="Zeigt letzte Log-Zeilen des Bots.")
async def bot_log(ia: discord.Interaction, zeilen: int = 20) -> None:
    if not await _nur_admin(ia):
        return
    from .paths import runtime_root as _rr

    p = _rr() / "bot.log"
    if not p.exists():
        await ia.response.send_message("Keine Log-Datei vorhanden.", ephemeral=True)
        return
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        await ia.response.send_message(f"Fehler: {exc}", ephemeral=True)
        return
    tail = "\n".join(text.splitlines()[-max(1, min(200, zeilen)):])
    await ia.response.send_message(_codeblock(tail), ephemeral=True)


# -------- Multi-PC --------
@bot_group.command(name="machine", description="Zeigt oder setzt den Namen dieser PC-Instanz.")
async def bot_machine(ia: discord.Interaction, neuer_name: str | None = None) -> None:
    if not await _nur_admin(ia):
        return
    if neuer_name is None:
        aktuell = config.get_machine_name()
        await ia.response.send_message(
            f"Machine-Name: **{aktuell}**\n"
            f"Zum Aendern: `/bot machine neuer_name:<name>` (nur a-z, 0-9, `-_.`)",
            ephemeral=True,
        )
        return
    config.set_machine_name(neuer_name)
    await ia.response.send_message(
        f"Machine-Name gesetzt: **{config.get_machine_name()}**", ephemeral=True
    )


@bot_group.command(name="kanal_binden", description="Bindet den Bot an einen Kanal (Multi-PC-Setup).")
async def bot_kanal_binden(
    ia: discord.Interaction, kanal: discord.TextChannel | None = None
) -> None:
    """Wenn gesetzt, reagiert dieser Bot nur auf Slash-Commands in diesem Kanal.
    So kann jeder PC seinen eigenen Command-Kanal haben."""
    if not await _nur_admin(ia):
        return
    if kanal is None:
        config.set_command_channel_id(None)
        await ia.response.send_message(
            "Kanal-Bindung aufgehoben - Bot reagiert jetzt in allen Kanaelen.",
            ephemeral=True,
        )
        return
    config.set_command_channel_id(kanal.id)
    await ia.response.send_message(
        f"Bot ({config.get_machine_name()}) reagiert jetzt nur in {kanal.mention}.",
        ephemeral=True,
    )


@bot_group.command(name="heartbeat", description="Status-Puls an-/ausschalten.")
async def bot_heartbeat(ia: discord.Interaction, an: bool) -> None:
    if not await _nur_admin(ia):
        return
    config.set_heartbeat_enabled(an)
    await ia.response.send_message(
        f"Heartbeat ist jetzt **{'AN' if an else 'AUS'}**. "
        f"Wirkt nach Neustart (`/bot neustart`).",
        ephemeral=True,
    )


@bot_group.command(name="status_kanal", description="Welcher Kanal fuer Heartbeats (Standard: #homectrl-status).")
async def bot_status_kanal(
    ia: discord.Interaction, kanal: discord.TextChannel | None = None
) -> None:
    if not await _nur_admin(ia):
        return
    if kanal is None:
        config.set_heartbeat_channel_id(None)
        await ia.response.send_message(
            f"Status-Kanal zurueckgesetzt. Standard-Suche: "
            f"#{config.get_heartbeat_channel_name()} oder #homectrl-status.",
            ephemeral=True,
        )
        return
    config.set_heartbeat_channel_id(kanal.id)
    await ia.response.send_message(
        f"Heartbeats gehen nach {kanal.mention} (machine={config.get_machine_name()}).",
        ephemeral=True,
    )


@bot_group.command(name="peers", description="Liste aller MoonStream-/HomeCtrl-Instanzen im Status-Kanal.")
async def bot_peers(ia: discord.Interaction) -> None:
    if not await _nur_in_guild(ia):
        return
    await ia.response.defer(ephemeral=True, thinking=True)
    ch = await heartbeat._finde_status_channel(ia.client)
    if ch is None:
        await ia.followup.send(
            f"Kein Status-Kanal gefunden (gesucht: #{config.get_heartbeat_channel_name()}).",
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
        await ia.followup.send("Keine Heartbeats gefunden.", ephemeral=True)
        return
    zeilen = ["**Instanzen im Status-Kanal:**"]
    for (rolle, machine), ts in sorted(neueste.items(), key=lambda x: -x[1]):
        alter = jetzt - ts
        if alter < 90:
            icon = "🟢"
        elif alter < 600:
            icon = "🟡"
        else:
            icon = "🔴"
        zeilen.append(f"{icon} `{rolle}@{machine}` - letzter Puls vor {alter}s")
    await ia.followup.send("\n".join(zeilen), ephemeral=True)


# --------------------------------- /hilfe ------------------------------------
@bot.tree.command(name="hilfe", description="Zeigt alle Commands.")
async def hilfe_cmd(ia: discord.Interaction) -> None:
    text = (
        f"**MoonStreamBot v{__version__}** - Commands\n\n"
        "**Browser-Stream:** `/stream start|stop|status`, `/stream fernsteuerung an|aus`\n"
        "**Moonlight:** `/moonlight sunshine_start|_stop|_status`, `/moonlight host_paket|steuer_paket`\n"
        "**Standort:** `/standort`\n"
        "**Live-Ueberwachung:** `/ueberwachung panel [sekunden]`, `/ueberwachung stopp`, "
        "`/ueberwachung alarme_setzen cpu ram disk [kanal]`, `/ueberwachung alarme_aus|_status`\n"
        "**System:** `/system info|festplatten|netzwerk|gpu|temperaturen|akku|usb|fenster|aktives_fenster|eingeloggt`\n"
        "**Prozesse:** `/prozess top sortiere:cpu|ram`, `/prozess suchen`, `/prozess beenden pid`, `/prozess starten pfad`\n"
        "**Dienste:** `/dienst status|start|stop name`, `/dienst liste`\n"
        "**Dateien:** `/datei ordner pfad`, `/datei herunterladen pfad`, `/datei groesse pfad`\n"
        "**PC:** `/pc info|screenshot|herunterfahren|neustart|abbrechen|sperren`\n"
        "          `/pc clipboard_lesen|clipboard_schreiben`, `/pc benachrichtigung`, `/pc sprechen`\n"
        "**Update:** `/update pruefen|jetzt|auto|kanal|repo`\n"
        "**Aufnehmen:** `/aufnehmen mikrofon|webcam|bildschirm_gif|bildschirm_foto|mikrofon_liste|monitore`\n"
        "**Apps:** `/apps minimieren_alle|wiederherstellen|schliessen_titel|schliessen_pid|alle_schliessen|deinstallieren`\n"
        "**Bot:** `/bot version|neustart|log`, `/bot machine|kanal_binden|heartbeat|status_kanal|peers`\n"
        "**System+:** `/system wlan_passwoerter|installierte_programme|verbindungen|cpu_pro_kern`\n"
        "**PC+:** `/pc tippen|tastenkombi|maus_klick|maus_scroll|lautstaerke|stumm|wallpaper|bildschirm_aus|bildschirm_an|datei_hochladen`"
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
                            f":arrow_double_up: **Neue Version {info['version']} verfuegbar** "
                            f"(aktuell {__version__}). "
                            f"{'Wird eingespielt ...' if config.get_update_auto_install() else 'Mit **/update jetzt** einspielen.'}"
                        )
                except Exception:
                    pass
            if config.get_update_auto_install() and updater.ist_gepackt():
                try:
                    await asyncio.to_thread(updater.auto_update_versuchen)
                except Exception as exc:
                    log.warning("Auto-Update fehlgeschlagen: %s", exc)
        except asyncio.CancelledError:
            return
        except Exception as exc:
            log.warning("Update-Loop: %s", exc)


# ---------------------------------- Lifecycle --------------------------------
@bot.event
async def on_ready() -> None:  # type: ignore[override]
    assert bot.user is not None
    print()
    print(f"  MoonStreamBot v{__version__} online als {bot.user} (ID {bot.user.id}).")
    print(f"  Server-ID: {config.get_guild_id()}  -  Update-Repo: {config.get_update_repo() or '(leer)'}")
    print("  /hilfe im Discord zeigt alle Commands.")
    print()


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
