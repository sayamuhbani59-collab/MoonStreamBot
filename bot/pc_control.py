"""Allgemeine PC-Befehle: Info, Herunterfahren, Neustart, Sperren, Screenshot."""
from __future__ import annotations

import ctypes
import io
import platform
import socket
import subprocess
from pathlib import Path


def pc_info() -> dict:
    import psutil

    try:
        import discord  # noqa: F401 - just to keep deps checked
    except Exception:
        pass
    boot = psutil.boot_time()
    import datetime as _dt

    boot_dt = _dt.datetime.fromtimestamp(boot).strftime("%d.%m.%Y %H:%M")
    hostname = socket.gethostname()
    try:
        local_ip = socket.gethostbyname(hostname)
    except Exception:
        local_ip = "?"
    return {
        "name": hostname,
        "benutzer": _username(),
        "os": platform.platform(),
        "ip_lokal": local_ip,
        "cpu_prozent": psutil.cpu_percent(interval=0.5),
        "ram_prozent": psutil.virtual_memory().percent,
        "hochgefahren": boot_dt,
    }


def _username() -> str:
    import os
    return os.environ.get("USERNAME") or os.environ.get("USER") or "?"


def shutdown(seconds: int = 30) -> None:
    subprocess.run(["shutdown", "/s", "/t", str(seconds), "/c", "MoonStreamBot: Herunterfahren"], check=False)


def reboot(seconds: int = 30) -> None:
    subprocess.run(["shutdown", "/r", "/t", str(seconds), "/c", "MoonStreamBot: Neustart"], check=False)


def abort_shutdown() -> None:
    subprocess.run(["shutdown", "/a"], check=False)


def lock() -> None:
    ctypes.windll.user32.LockWorkStation()


def screenshot(target: Path) -> Path:
    """Alle Monitore in ein PNG."""
    from PIL import ImageGrab

    img = ImageGrab.grab(all_screens=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(target), "PNG", optimize=True)
    return target
