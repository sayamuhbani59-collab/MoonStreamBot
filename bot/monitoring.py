"""Live-Panel und Schwellwert-Alarme fuer die PC-Ueberwachung."""
from __future__ import annotations

import asyncio
import datetime as _dt
import logging
from dataclasses import dataclass, field
from typing import Optional

import discord

from . import config, sysinfo

log = logging.getLogger("moonstream.monitor")


@dataclass
class AlarmSchwellen:
    cpu: float | None = None  # Prozent
    ram: float | None = None
    disk: float | None = None  # kleinster freier Prozentsatz
    kanal_id: int | None = None  # wo gewarnt wird
    cooldown_sek: int = 300  # nicht oefter als alle 5 min warnen

    @classmethod
    def laden(cls) -> "AlarmSchwellen":
        cfg = config.load_config()
        a = cfg.get("alarme", {}) or {}
        return cls(
            cpu=a.get("cpu"),
            ram=a.get("ram"),
            disk=a.get("disk"),
            kanal_id=a.get("kanal_id"),
            cooldown_sek=int(a.get("cooldown_sek", 300)),
        )

    def speichern(self) -> None:
        cfg = config.load_config()
        cfg["alarme"] = {
            "cpu": self.cpu,
            "ram": self.ram,
            "disk": self.disk,
            "kanal_id": self.kanal_id,
            "cooldown_sek": self.cooldown_sek,
        }
        config.save_config(cfg)


@dataclass
class PanelState:
    channel_id: int = 0
    message_id: int = 0
    aktiv: bool = False
    task: Optional[asyncio.Task] = field(default=None, repr=False)


panel_state = PanelState()
alarm_state: dict[str, float] = {}  # letzter Alarm-Zeitpunkt je Kategorie


def _formatiere_embed() -> discord.Embed:
    info = sysinfo.basis_info()
    disks = sysinfo.festplatten()
    rx, tx = sysinfo.netz_rate_mbit()
    gpu = sysinfo.gpu_info()
    akku = sysinfo.akku()

    embed = discord.Embed(
        title=f"PC-Ueberwachung: {info['hostname']}",
        colour=_farbe_fuer(info["cpu_prozent"]),
        timestamp=_dt.datetime.now(),
    )
    embed.add_field(
        name="CPU",
        value=(
            f"**{info['cpu_prozent']:.0f} %** "
            f"({info['cpu_kerne_logisch']} log./{info['cpu_kerne_physisch']} phys. Kerne)\n"
            f"`{info['cpu_modell']}`\n"
            f"User: {info['cpu_user']:.0f} %  Sys: {info['cpu_system']:.0f} %  Idle: {info['cpu_idle']:.0f} %"
        ),
        inline=False,
    )
    embed.add_field(
        name="RAM",
        value=f"**{info['ram_prozent']:.0f} %** - {info['ram_benutzt_gb']:.1f} / {info['ram_gesamt_gb']:.1f} GB",
        inline=True,
    )
    embed.add_field(
        name="Swap",
        value=f"{info['swap_prozent']:.0f} % von {info['swap_gesamt_gb']:.1f} GB",
        inline=True,
    )
    if akku:
        s = f"{akku['prozent']:.0f} %" + (" (am Strom)" if akku["am_strom"] else " (Akku)")
        if akku["restzeit_minuten"]:
            s += f"  Rest ~{akku['restzeit_minuten']} min"
        embed.add_field(name="Akku", value=s, inline=True)
    disk_lines = [
        f"`{d['laufwerk']:<4}` **{d['prozent']:.0f} %** frei {d['frei_gb']:.1f} GB / {d['gesamt_gb']:.1f} GB"
        for d in disks[:6]
    ]
    if disk_lines:
        embed.add_field(name="Festplatten", value="\n".join(disk_lines), inline=False)
    embed.add_field(
        name="Netzwerk (1s-Fenster)",
        value=f"DL: **{rx:.1f}** MBit/s - UL: **{tx:.1f}** MBit/s",
        inline=False,
    )
    if gpu:
        gpu_lines = []
        for g in gpu[:3]:
            if g["auslastung"] >= 0:
                vram = (
                    f" - VRAM {g['vram_benutzt_mb']} / {g['vram_gesamt_mb']} MB"
                    if g["vram_gesamt_mb"] else ""
                )
                temp = f" - {g['temperatur_c']:.0f} C" if g["temperatur_c"] >= 0 else ""
                gpu_lines.append(f"**{g['name']}**: {g['auslastung']:.0f} %{vram}{temp}")
            else:
                gpu_lines.append(f"**{g['name']}**  _({g['quelle']})_")
        embed.add_field(name="GPU", value="\n".join(gpu_lines), inline=False)
    embed.set_footer(text=f"Hochgefahren: {info['boot_zeit']} - laeuft {info['laufzeit']}")
    return embed


def _farbe_fuer(cpu_prozent: float) -> discord.Colour:
    if cpu_prozent >= 90:
        return discord.Colour.red()
    if cpu_prozent >= 70:
        return discord.Colour.orange()
    if cpu_prozent >= 40:
        return discord.Colour.gold()
    return discord.Colour.green()


async def start_panel(ia: discord.Interaction, intervall_sek: int = 30) -> None:
    global panel_state
    await stop_panel()
    embed = _formatiere_embed()
    msg = await ia.channel.send(embed=embed)
    panel_state = PanelState(channel_id=ia.channel_id or 0, message_id=msg.id, aktiv=True)
    panel_state.task = asyncio.create_task(_panel_loop(ia.client, msg.channel, msg.id, intervall_sek))


async def _panel_loop(client: discord.Client, channel: discord.abc.Messageable, msg_id: int, intervall: int) -> None:
    try:
        while panel_state.aktiv and panel_state.message_id == msg_id:
            await asyncio.sleep(intervall)
            if not panel_state.aktiv:
                return
            try:
                msg = await channel.fetch_message(msg_id)
                await msg.edit(embed=_formatiere_embed())
            except discord.NotFound:
                panel_state.aktiv = False
                return
            except Exception as exc:
                log.warning("Panel-Update fehlgeschlagen: %s", exc)
    except asyncio.CancelledError:
        return


async def stop_panel() -> bool:
    if panel_state.task is not None:
        panel_state.aktiv = False
        panel_state.task.cancel()
        try:
            await panel_state.task
        except (asyncio.CancelledError, Exception):
            pass
        panel_state.task = None
        return True
    return False


# ---------- Alarme ----------
async def alarm_loop(client: discord.Client) -> None:
    """Prueft im Hintergrund alle 30 s die Schwellwerte und schickt eine Warnung."""
    while True:
        try:
            await asyncio.sleep(30)
            schw = AlarmSchwellen.laden()
            if not (schw.cpu or schw.ram or schw.disk) or not schw.kanal_id:
                continue
            info = sysinfo.basis_info()
            disks = sysinfo.festplatten()
            jetzt = _dt.datetime.now().timestamp()

            alarme: list[str] = []
            if schw.cpu and info["cpu_prozent"] >= schw.cpu:
                if jetzt - alarm_state.get("cpu", 0) >= schw.cooldown_sek:
                    alarme.append(f":fire: **CPU {info['cpu_prozent']:.0f} %** (Schwelle {schw.cpu:.0f} %)")
                    alarm_state["cpu"] = jetzt
            if schw.ram and info["ram_prozent"] >= schw.ram:
                if jetzt - alarm_state.get("ram", 0) >= schw.cooldown_sek:
                    alarme.append(f":warning: **RAM {info['ram_prozent']:.0f} %** (Schwelle {schw.ram:.0f} %)")
                    alarm_state["ram"] = jetzt
            if schw.disk:
                voll = [d for d in disks if d["prozent"] >= schw.disk]
                if voll and jetzt - alarm_state.get("disk", 0) >= schw.cooldown_sek:
                    inhalt = ", ".join(f"{d['laufwerk']} {d['prozent']:.0f}%" for d in voll)
                    alarme.append(f":floppy_disk: **Festplatte(n) voll:** {inhalt} (Schwelle {schw.disk:.0f} %)")
                    alarm_state["disk"] = jetzt

            if alarme:
                try:
                    ch = client.get_channel(int(schw.kanal_id)) or await client.fetch_channel(int(schw.kanal_id))
                    if ch:
                        await ch.send("\n".join(alarme))
                except Exception as exc:
                    log.warning("Alarm senden fehlgeschlagen: %s", exc)
        except asyncio.CancelledError:
            return
        except Exception as exc:  # pragma: no cover - Hintergrundtask
            log.warning("Alarm-Loop: %s", exc)
