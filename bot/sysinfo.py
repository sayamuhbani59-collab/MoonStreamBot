"""System-Info: CPU, RAM, GPU, Disk, Netzwerk, Temperaturen, Akku, Fenster."""
from __future__ import annotations

import ctypes
import datetime as _dt
import os
import platform
import socket
import subprocess
from pathlib import Path
from typing import Iterable


# ---------- CPU / RAM / Uptime ----------
def basis_info() -> dict:
    import psutil

    cpu_times = psutil.cpu_times_percent(interval=0.0)
    vm = psutil.virtual_memory()
    sw = psutil.swap_memory()
    boot = psutil.boot_time()
    jetzt = _dt.datetime.now()
    laufzeit = jetzt - _dt.datetime.fromtimestamp(boot)
    return {
        "hostname": socket.gethostname(),
        "benutzer": os.environ.get("USERNAME") or "?",
        "os": platform.platform(),
        "os_version": platform.version(),
        "cpu_modell": _cpu_name(),
        "cpu_kerne_physisch": psutil.cpu_count(logical=False) or 0,
        "cpu_kerne_logisch": psutil.cpu_count(logical=True) or 0,
        "cpu_prozent": psutil.cpu_percent(interval=0.3),
        "cpu_frequenz_mhz": (psutil.cpu_freq().current if psutil.cpu_freq() else 0),
        "cpu_user": cpu_times.user,
        "cpu_system": cpu_times.system,
        "cpu_idle": cpu_times.idle,
        "ram_gesamt_gb": round(vm.total / 1024**3, 2),
        "ram_benutzt_gb": round(vm.used / 1024**3, 2),
        "ram_prozent": vm.percent,
        "swap_gesamt_gb": round(sw.total / 1024**3, 2),
        "swap_prozent": sw.percent,
        "boot_zeit": _dt.datetime.fromtimestamp(boot).strftime("%d.%m.%Y %H:%M:%S"),
        "laufzeit": _format_timedelta(laufzeit),
    }


def _format_timedelta(td: _dt.timedelta) -> str:
    sek = int(td.total_seconds())
    tage, rest = divmod(sek, 86400)
    stunden, rest = divmod(rest, 3600)
    minuten, _ = divmod(rest, 60)
    teile = []
    if tage:
        teile.append(f"{tage} Tag(e)")
    teile.append(f"{stunden:02d}:{minuten:02d} h")
    return " ".join(teile)


def _cpu_name() -> str:
    try:
        import winreg
    except Exception:
        return platform.processor() or "?"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
            return str(winreg.QueryValueEx(k, "ProcessorNameString")[0]).strip()
    except Exception:
        return platform.processor() or "?"


# ---------- Festplatten ----------
def festplatten() -> list[dict]:
    import psutil

    liste: list[dict] = []
    for p in psutil.disk_partitions(all=False):
        try:
            u = psutil.disk_usage(p.mountpoint)
        except Exception:
            continue
        liste.append({
            "laufwerk": p.device,
            "mountpoint": p.mountpoint,
            "fs": p.fstype,
            "gesamt_gb": round(u.total / 1024**3, 1),
            "benutzt_gb": round(u.used / 1024**3, 1),
            "frei_gb": round(u.free / 1024**3, 1),
            "prozent": u.percent,
        })
    return liste


# ---------- Netzwerk ----------
def netzwerk_interfaces() -> list[dict]:
    import psutil

    addrs = psutil.net_if_addrs()
    stats = psutil.net_if_stats()
    counters = psutil.net_io_counters(pernic=True)
    liste: list[dict] = []
    for name, al in addrs.items():
        ip4 = next((a.address for a in al if a.family == socket.AF_INET), "")
        ip6 = next((a.address for a in al if a.family == socket.AF_INET6), "")
        mac = next((a.address for a in al if getattr(a, "family", None) and a.family.name == "AF_LINK"), "")
        st = stats.get(name)
        cnt = counters.get(name)
        liste.append({
            "name": name,
            "ip4": ip4,
            "ip6": ip6,
            "mac": mac,
            "oben": bool(st and st.isup),
            "speed_mbit": st.speed if st else 0,
            "rx_mb": round((cnt.bytes_recv if cnt else 0) / 1024**2, 1),
            "tx_mb": round((cnt.bytes_sent if cnt else 0) / 1024**2, 1),
        })
    return liste


def netz_rate_mbit() -> tuple[float, float]:
    """Misst grob Download/Upload in MBit/s ueber ein 1-Sekunden-Fenster."""
    import time

    import psutil

    a = psutil.net_io_counters()
    time.sleep(1.0)
    b = psutil.net_io_counters()
    rx = (b.bytes_recv - a.bytes_recv) * 8 / 1_000_000
    tx = (b.bytes_sent - a.bytes_sent) * 8 / 1_000_000
    return rx, tx


def oeffentliche_ip() -> str:
    try:
        import urllib.request

        req = urllib.request.Request("https://api.ipify.org", headers={"User-Agent": "MoonStreamBot"})
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.read().decode().strip()
    except Exception:
        return "?"


# ---------- GPU ----------
def gpu_info() -> list[dict]:
    """Erkennt NVIDIA via nvidia-smi, sonst allgemein via WMI."""
    liste: list[dict] = []
    nv = _gpu_nvidia_smi()
    if nv:
        liste.extend(nv)
    wmi_gpus = _gpu_wmi()
    for g in wmi_gpus:
        if not any(l["name"] == g["name"] for l in liste):
            liste.append(g)
    return liste


def _gpu_nvidia_smi() -> list[dict]:
    try:
        r = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=6,
            creationflags=0x08000000,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return []
    if r.returncode != 0:
        return []
    out = []
    for line in r.stdout.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 5:
            continue
        out.append({
            "name": parts[0],
            "auslastung": float(parts[1]) if parts[1].replace(".", "").isdigit() else 0.0,
            "vram_benutzt_mb": int(float(parts[2])) if parts[2] else 0,
            "vram_gesamt_mb": int(float(parts[3])) if parts[3] else 0,
            "temperatur_c": float(parts[4]) if parts[4].replace(".", "").isdigit() else 0.0,
            "quelle": "nvidia-smi",
        })
    return out


def _gpu_wmi() -> list[dict]:
    try:
        r = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "Get-CimInstance Win32_VideoController | "
                "Select-Object -ExpandProperty Name",
            ],
            capture_output=True,
            text=True,
            timeout=6,
            creationflags=0x08000000,
        )
    except Exception:
        return []
    if r.returncode != 0:
        return []
    out = []
    for name in (line.strip() for line in r.stdout.splitlines() if line.strip()):
        out.append({
            "name": name,
            "auslastung": -1,
            "vram_benutzt_mb": 0,
            "vram_gesamt_mb": 0,
            "temperatur_c": -1,
            "quelle": "WMI",
        })
    return out


# ---------- Temperaturen ----------
def temperaturen() -> dict:
    """CPU-Temp via OpenHardwareMonitor-WMI-Namespace, falls vorhanden.

    Ohne OHM: Windows liefert MSAcpi_ThermalZoneTemperature, meist 27.3 °C offsets.
    """
    temps: dict = {"cpu_c": None, "mb_c": None, "quellen": []}
    # Versuch 1: OpenHardwareMonitor
    try:
        r = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "Get-CimInstance -Namespace root\\OpenHardwareMonitor -Class Sensor "
                "-ErrorAction Stop | Where-Object { $_.SensorType -eq 'Temperature' } | "
                "Select-Object -Property Name,Value,Parent | ConvertTo-Json -Compress",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=0x08000000,
        )
        if r.returncode == 0 and r.stdout.strip():
            import json as _j

            data = _j.loads(r.stdout)
            if isinstance(data, dict):
                data = [data]
            for s in data:
                n = str(s.get("Name", "")).lower()
                v = s.get("Value")
                if v is None:
                    continue
                if "cpu" in n or "package" in n:
                    temps["cpu_c"] = round(float(v), 1)
                if "mainboard" in n or "motherboard" in n or "board" in n:
                    temps["mb_c"] = round(float(v), 1)
            temps["quellen"].append("OpenHardwareMonitor")
            return temps
    except Exception:
        pass
    # Versuch 2: ACPI (ungenau, Offset 273.15 K)
    try:
        r = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "Get-CimInstance -Namespace root\\WMI -Class MSAcpi_ThermalZoneTemperature | "
                "Select-Object -ExpandProperty CurrentTemperature",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=0x08000000,
        )
        vals = [int(x) for x in r.stdout.split() if x.strip().isdigit()]
        if vals:
            c = round(vals[0] / 10.0 - 273.15, 1)
            temps["cpu_c"] = c
            temps["quellen"].append("ACPI-ThermalZone (ungenau)")
    except Exception:
        pass
    return temps


# ---------- Akku ----------
def akku() -> dict | None:
    import psutil

    batt = psutil.sensors_battery()
    if batt is None:
        return None
    rem = batt.secsleft if batt.secsleft and batt.secsleft > 0 else None
    return {
        "prozent": round(batt.percent, 1),
        "am_strom": bool(batt.power_plugged),
        "restzeit_minuten": round(rem / 60) if rem else None,
    }


# ---------- Fenster / Aktives Fenster ----------
def offene_fenster(max_n: int = 30) -> list[dict]:
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    EnumWindows = user32.EnumWindows
    EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    GetWindowText = user32.GetWindowTextW
    GetWindowTextLength = user32.GetWindowTextLengthW
    IsWindowVisible = user32.IsWindowVisible
    GetWindowThreadProcessId = user32.GetWindowThreadProcessId

    fenster: list[dict] = []
    seen_pids: set[int] = set()

    def _cb(hwnd, _lp):
        if not IsWindowVisible(hwnd):
            return True
        length = GetWindowTextLength(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        GetWindowText(hwnd, buf, length + 1)
        title = buf.value.strip()
        if not title:
            return True
        pid = ctypes.c_ulong(0)
        GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in seen_pids:
            return True
        seen_pids.add(pid.value)
        fenster.append({"titel": title, "pid": pid.value})
        return len(fenster) < max_n

    EnumWindows(EnumWindowsProc(_cb), 0)
    return fenster


def aktives_fenster() -> dict:
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    pid = ctypes.c_ulong(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    name = ""
    try:
        import psutil

        p = psutil.Process(pid.value)
        name = p.name()
    except Exception:
        pass
    return {"titel": buf.value.strip(), "pid": pid.value, "prozess": name}


# ---------- USB / Geraete ----------
def usb_geraete() -> list[str]:
    try:
        r = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "Get-PnpDevice -PresentOnly -Class USB | "
                "Where-Object { $_.Status -eq 'OK' } | "
                "Select-Object -ExpandProperty FriendlyName",
            ],
            capture_output=True,
            text=True,
            timeout=6,
            creationflags=0x08000000,
        )
        return [l.strip() for l in r.stdout.splitlines() if l.strip()]
    except Exception:
        return []


# ---------- Eingeloggte User ----------
def eingeloggte_user() -> list[str]:
    import psutil

    liste = []
    for u in psutil.users():
        try:
            when = _dt.datetime.fromtimestamp(u.started).strftime("%d.%m. %H:%M")
        except Exception:
            when = "?"
        liste.append(f"{u.name} (seit {when}){' - ' + u.terminal if u.terminal else ''}")
    return liste
