"""Cloudflare Browser-Stream Steuerung (nutzt die mitgepackten PS1-Skripte)."""
from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path
from typing import Optional

from .paths import resource_root, work_root


def _stream_dir() -> Path:
    """Arbeitsordner fuer den Cloudflare-Stream.

    Kopiert die Vorlage aus den Ressourcen bei Bedarf. Enthaelt dann nach dem
    ersten Start auch 'Aktueller Link.txt', 'profile/', 'cloudflared.exe' etc.
    """
    target = work_root() / "stream"
    if not target.exists():
        src = resource_root() / "stream_cloudflare"
        target.mkdir(parents=True, exist_ok=True)
        app_dst = target / "app"
        app_dst.mkdir(parents=True, exist_ok=True)
        for entry in src.iterdir():
            if entry.name in {"Einstellungen.template.txt"}:
                continue
            dst = app_dst / entry.name if entry.is_file() else app_dst / entry.name
            if entry.is_dir():
                shutil.copytree(entry, dst, dirs_exist_ok=True)
            else:
                shutil.copy2(entry, dst)
        tpl = src / "Einstellungen.template.txt"
        if tpl.exists():
            (target / "Einstellungen.txt").write_text(tpl.read_text(encoding="utf-8"), encoding="utf-8")
        (target / "Aktueller Link.txt").write_text(
            "Der Stream ist aus.\r\nBeim naechsten Start steht hier der neue Link.\r\n",
            encoding="utf-8",
        )
    return target


def _app_dir() -> Path:
    return _stream_dir() / "app"


def _link_file() -> Path:
    return _stream_dir() / "Aktueller Link.txt"


def is_running() -> bool:
    import psutil

    key = str(_app_dir()).lower()
    for p in psutil.process_iter(attrs=["name", "cmdline"]):
        try:
            name = (p.info["name"] or "").lower()
            cl = " ".join(p.info["cmdline"] or []).lower()
            if name in {"cloudflared.exe", "powershell.exe", "pwsh.exe"} and key in cl:
                return True
        except Exception:
            continue
    return False


def _run_hidden(ps1_name: str, wait: bool = False) -> subprocess.Popen:
    app = _app_dir()
    cmd = [
        "powershell.exe",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-WindowStyle",
        "Hidden",
        "-File",
        str(app / ps1_name),
    ]
    CREATE_NO_WINDOW = 0x08000000
    DETACHED_PROCESS = 0x00000008
    flags = CREATE_NO_WINDOW | (0 if wait else DETACHED_PROCESS)
    proc = subprocess.Popen(
        cmd,
        cwd=str(app),
        creationflags=flags,
        close_fds=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if wait:
        proc.wait(timeout=60)
    return proc


def start_stream() -> None:
    _stream_dir()  # sorgt fuer Setup
    _run_hidden("server.ps1", wait=False)


def stop_stream() -> None:
    _run_hidden("stop.ps1", wait=True)


def start_remote_control() -> None:
    _run_hidden("agent.ps1", wait=False)


def stop_remote_control() -> None:
    _run_hidden("fernsteuerung-aus.ps1", wait=True)


def read_current_link(timeout: float = 20.0) -> tuple[Optional[str], str]:
    """Wartet bis zu `timeout` Sekunden auf einen Link, liefert (link, voller_text)."""
    lf = _link_file()
    deadline = time.monotonic() + timeout
    text = ""
    while time.monotonic() < deadline:
        try:
            text = lf.read_text(encoding="utf-8", errors="replace")
        except FileNotFoundError:
            text = ""
        for line in text.splitlines():
            s = line.strip()
            if s.startswith("http://") or s.startswith("https://"):
                return s, text
        time.sleep(1.0)
    return None, text


def status_text() -> str:
    try:
        txt = _link_file().read_text(encoding="utf-8", errors="replace").strip()
    except Exception:
        txt = "(keine Link-Datei gefunden)"
    return txt
