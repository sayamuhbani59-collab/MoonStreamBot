"""Pfad-Helper: funktioniert sowohl als Python-Skript als auch in der gepackten EXE."""
import os
import sys
from pathlib import Path


def is_frozen() -> bool:
    return getattr(sys, "frozen", False)


def resource_root() -> Path:
    """Verzeichnis mit mitgepackten Ressourcen (resources/...).

    - Dev-Modus: <repo>/resources
    - PyInstaller --onefile: sys._MEIPASS/resources
    """
    if is_frozen():
        return Path(sys._MEIPASS) / "resources"  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent.parent / "resources"


def runtime_root() -> Path:
    """Dauerhafter Datenordner neben der EXE (fuer Token, Logs, Konfig).

    Respects MSB_RUNTIME_ROOT env var (useful for tests + for the BAT that
    writes preset.txt into a known location before launching the installer).
    """
    override = os.environ.get("MSB_RUNTIME_ROOT")
    if override:
        folder = Path(override)
        folder.mkdir(parents=True, exist_ok=True)
        return folder
    if is_frozen():
        base = Path(sys.executable).resolve().parent
    else:
        base = Path(__file__).resolve().parent.parent
    folder = base / "MoonStreamBot-Daten"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def work_root() -> Path:
    """Arbeitsordner fuer entpackte Ressourcen (mutable Kopie der ps1-Skripte).

    In --onefile ist sys._MEIPASS read-only / wird bei jedem Start neu angelegt,
    deshalb kopieren wir den stream_cloudflare-Ordner bei Bedarf hierher.
    """
    folder = runtime_root() / "work"
    folder.mkdir(parents=True, exist_ok=True)
    return folder
