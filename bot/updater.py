"""Auto-Update via GitHub Releases.

- Vergleicht __version__ mit dem 'tag_name' des neuesten Releases.
- Laedt das Asset 'MoonStreamBot.exe' herunter und tauscht die eigene EXE aus.
- Der Austausch passiert ueber ein Helper-Skript, weil Windows die laufende EXE
  nicht ueberschreiben kann: wir benennen die alte EXE um, legen die neue hin
  und starten die neue; beim naechsten Start raeumt die neue EXE die .old weg.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Optional

from . import __version__, config

log = logging.getLogger("moonstream.updater")

UA = f"MoonStreamBot/{__version__}"


def _ver_tupel(v: str) -> tuple[int, ...]:
    m = re.findall(r"\d+", v or "")
    return tuple(int(x) for x in m) if m else (0,)


def ist_neuer(remote: str, local: str) -> bool:
    return _ver_tupel(remote) > _ver_tupel(local)


def _api(repo: str, pfad: str) -> dict:
    url = f"https://api.github.com/repos/{repo}{pfad}"
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=15, context=ctx) as r:
        return json.loads(r.read().decode("utf-8"))


def pruefe_neues_release() -> Optional[dict]:
    """Rueckgabe: None oder {'version': str, 'asset_url': str, 'name': str, 'notes': str}."""
    repo = config.get_update_repo()
    if not repo:
        return None
    try:
        rel = _api(repo, "/releases/latest")
    except urllib.error.HTTPError as exc:
        log.info("Update-Check: %s", exc)
        return None
    except Exception as exc:
        log.info("Update-Check Fehler: %s", exc)
        return None
    tag = (rel.get("tag_name") or "").lstrip("v")
    if not tag or not ist_neuer(tag, __version__):
        return None
    for a in rel.get("assets", []) or []:
        name = a.get("name") or ""
        if name.lower() == "moonstreambot.exe":
            return {
                "version": tag,
                "asset_url": a.get("browser_download_url") or "",
                "name": name,
                "notes": rel.get("body", "") or "",
            }
    return None


def herunterladen(asset_url: str, ziel: Path) -> None:
    req = urllib.request.Request(asset_url, headers={"User-Agent": UA})
    ctx = ssl.create_default_context()
    ziel.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(req, timeout=120, context=ctx) as r, open(ziel, "wb") as f:
        shutil.copyfileobj(r, f)


def ist_gepackt() -> bool:
    return getattr(sys, "frozen", False)


def _eigene_exe() -> Path:
    return Path(sys.executable).resolve()


def _cleanup_alt() -> None:
    try:
        alt = _eigene_exe().with_suffix(".old.exe")
        if alt.exists():
            alt.unlink(missing_ok=True)
    except Exception:
        pass


def installiere_und_neu_starten(neue_exe: Path) -> None:
    """Swap the running EXE with `neue_exe` and respawn.

    Uses a PowerShell helper (Start-Process is far more reliable than cmd's
    `start` from a detached subprocess; the old cmd-based variant silently
    failed to respawn on some systems in v1.2.x).
    """
    if not ist_gepackt():
        raise RuntimeError("Auto-Update nur in der gepackten EXE moeglich.")

    exe = _eigene_exe()
    cwd = exe.parent
    alt = exe.with_suffix(".old.exe")
    neu_quelle = neue_exe.resolve()

    def q(p: Path | str) -> str:
        # PowerShell: Single-quoted literal path, double any embedded quote.
        return "'" + str(p).replace("'", "''") + "'"

    ps_path = Path(tempfile.gettempdir()) / f"moonstream_update_{os.getpid()}.ps1"
    skript = (
        "$ErrorActionPreference = 'Continue'\r\n"
        "Start-Sleep -Seconds 2\r\n"
        f"if (Test-Path -LiteralPath {q(alt)}) {{ Remove-Item -Force -LiteralPath {q(alt)} }}\r\n"
        "for ($i = 0; $i -lt 30; $i++) {\r\n"
        f"    try {{ Rename-Item -LiteralPath {q(exe)} -NewName {q(alt.name)} -ErrorAction Stop; break }}\r\n"
        "    catch { Start-Sleep -Milliseconds 500 }\r\n"
        "}\r\n"
        f"Move-Item -Force -LiteralPath {q(neu_quelle)} -Destination {q(exe)}\r\n"
        f"Start-Process -FilePath {q(exe)} -WorkingDirectory {q(cwd)}\r\n"
        f"Remove-Item -Force -LiteralPath {q(ps_path)}\r\n"
    )
    ps_path.write_text(skript, encoding="utf-8")

    subprocess.Popen(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy", "Bypass",
            "-File", str(ps_path),
        ],
        cwd=str(cwd),
        creationflags=0x00000008 | 0x08000000,  # DETACHED | NO_WINDOW
        close_fds=True,
    )
    os._exit(0)


def auto_update_versuchen() -> tuple[bool, str]:
    """Einmaliger Check + Download + Austausch. Blockiert nicht lange.

    Rueckgabe: (hat_update_eingespielt, nachricht)
    """
    _cleanup_alt()
    info = pruefe_neues_release()
    if info is None:
        return False, "Keine neuere Version gefunden."
    if not ist_gepackt():
        return False, f"Neue Version {info['version']} verfuegbar, aber nur gepackte EXE kann sich selbst aktualisieren."
    temp = Path(tempfile.gettempdir()) / f"MoonStreamBot_new_{info['version']}.exe"
    try:
        herunterladen(info["asset_url"], temp)
    except Exception as exc:
        return False, f"Download fehlgeschlagen: {exc}"
    installiere_und_neu_starten(temp)
    return True, f"Update auf {info['version']} wird eingespielt (Bot startet neu)."
