"""Moonlight/Sunshine: liefert die Setup-ZIPs und steuert einen lokal installierten Sunshine-Dienst."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from .paths import resource_root


def host_zip() -> Path:
    return resource_root() / "moonlight" / "Host-PC-Setup.zip"


def steuer_zip() -> Path:
    return resource_root() / "moonlight" / "Steuer-PC-Setup.zip"


def _portable_sunshine_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", "")) / "SunshinePortable"


def sunshine_installed() -> bool:
    return _portable_sunshine_dir().exists() or _find_sunshine_exe() is not None


def _find_sunshine_exe() -> Path | None:
    kandidaten = [
        _portable_sunshine_dir() / "sunshine.exe",
        Path("C:/Program Files/Sunshine/sunshine.exe"),
        Path("C:/Program Files (x86)/Sunshine/sunshine.exe"),
    ]
    for p in kandidaten:
        if p.exists():
            return p
    return None


def sunshine_running() -> bool:
    import psutil
    for p in psutil.process_iter(attrs=["name"]):
        try:
            if (p.info["name"] or "").lower() == "sunshine.exe":
                return True
        except Exception:
            continue
    return False


def sunshine_start() -> bool:
    exe = _find_sunshine_exe()
    if exe is None:
        return False
    subprocess.Popen(
        [str(exe)],
        cwd=str(exe.parent),
        creationflags=0x00000008,  # DETACHED_PROCESS
        close_fds=True,
    )
    return True


def sunshine_stop() -> bool:
    import psutil
    getroffen = False
    for p in psutil.process_iter(attrs=["name"]):
        try:
            if (p.info["name"] or "").lower() == "sunshine.exe":
                p.terminate()
                getroffen = True
        except Exception:
            continue
    return getroffen
