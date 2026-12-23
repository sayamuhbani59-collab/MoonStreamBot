"""Prozesse auflisten, suchen, beenden, starten."""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Literal


def top_prozesse(sortiere: Literal["cpu", "ram"] = "cpu", anzahl: int = 15) -> list[dict]:
    import psutil

    # Erster Durchlauf zum Initialisieren (cpu_percent liefert 0 beim ersten Aufruf)
    for p in psutil.process_iter():
        try:
            p.cpu_percent(interval=None)
        except Exception:
            continue
    import time

    time.sleep(0.4)

    rows: list[dict] = []
    for p in psutil.process_iter(attrs=["pid", "name", "username", "memory_info"]):
        try:
            cpu = p.cpu_percent(interval=None)
            mem = p.info["memory_info"]
            rss_mb = round((mem.rss if mem else 0) / 1024**2, 1)
            rows.append({
                "pid": p.info["pid"],
                "name": p.info["name"] or "?",
                "user": p.info.get("username") or "?",
                "cpu": cpu,
                "ram_mb": rss_mb,
            })
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    key = "cpu" if sortiere == "cpu" else "ram_mb"
    rows.sort(key=lambda r: r[key], reverse=True)
    return rows[:anzahl]


def suchen(begriff: str) -> list[dict]:
    import psutil

    begriff_l = begriff.lower()
    treffer: list[dict] = []
    for p in psutil.process_iter(attrs=["pid", "name", "username"]):
        try:
            name = (p.info["name"] or "").lower()
            if begriff_l in name:
                treffer.append({"pid": p.info["pid"], "name": p.info["name"], "user": p.info.get("username") or "?"})
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    treffer.sort(key=lambda r: r["name"].lower())
    return treffer


def beenden(pid: int, force: bool = False) -> tuple[bool, str]:
    import psutil

    try:
        p = psutil.Process(pid)
        name = p.name()
        if force:
            p.kill()
        else:
            p.terminate()
        try:
            p.wait(timeout=5)
        except psutil.TimeoutExpired:
            p.kill()
        return True, f"Prozess {name} (PID {pid}) beendet."
    except psutil.NoSuchProcess:
        return False, f"PID {pid} existiert nicht."
    except psutil.AccessDenied:
        return False, f"Kein Zugriff auf PID {pid} (Admin noetig?)."
    except Exception as exc:
        return False, f"Fehler: {exc}"


def starten(pfad: str, argumente: str = "") -> tuple[bool, str]:
    p = Path(pfad)
    if not p.exists():
        return False, f"Pfad existiert nicht: {pfad}"
    try:
        cmd = [str(p)]
        if argumente.strip():
            import shlex

            cmd.extend(shlex.split(argumente, posix=False))
        proc = subprocess.Popen(
            cmd,
            cwd=str(p.parent),
            creationflags=0x00000008,  # DETACHED_PROCESS
            close_fds=True,
        )
        return True, f"Gestartet (PID {proc.pid})."
    except Exception as exc:
        return False, f"Fehler: {exc}"
