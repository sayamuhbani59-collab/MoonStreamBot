"""PC-Standort - ruft die mitgepackte PcStandort.exe auf und liest das Ergebnis.

Die Original-EXE ist eine WinForms-GUI. Wir rufen sie auf und lesen anschliessend
die geschriebene 'standorte.csv' + den Google-Maps-Link.
"""
from __future__ import annotations

import csv
import shutil
import subprocess
import time
from pathlib import Path

from .paths import resource_root, work_root


def _ort_dir() -> Path:
    target = work_root() / "ort"
    if not target.exists():
        src = resource_root() / "ort"
        shutil.copytree(src, target, dirs_exist_ok=True)
    return target


def _csv_path() -> Path:
    return _ort_dir() / "standorte.csv"


def ermittle_standort(timeout_sec: int = 120) -> dict | None:
    """Startet PcStandort.exe, wartet auf neuen Eintrag in standorte.csv.

    Rueckgabe: dict mit 'adresse', 'stockwerk', 'lat', 'lon', 'genauigkeit',
    'quelle', 'maps' oder None.
    """
    ordner = _ort_dir()
    exe = ordner / "PcStandort.exe"
    if not exe.exists():
        return None
    csvp = _csv_path()
    vorher = _letzter_eintrag(csvp)
    # EXE als neuer Prozess starten
    try:
        subprocess.Popen(
            [str(exe)],
            cwd=str(ordner),
            creationflags=0x00000008,  # DETACHED_PROCESS
            close_fds=True,
        )
    except Exception:
        return None
    # auf frischen Eintrag warten
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        time.sleep(2.0)
        neu = _letzter_eintrag(csvp)
        if neu and neu != vorher:
            return neu
    return None


def _letzter_eintrag(csv_file: Path) -> dict | None:
    if not csv_file.exists():
        return None
    try:
        with csv_file.open("r", encoding="utf-8", newline="") as f:
            rows = list(csv.reader(f, delimiter=";"))
        if len(rows) < 2:
            return None
        header = rows[0]
        last = rows[-1]
        row = dict(zip(header, last))
        return {
            "zeit": row.get("Zeit", ""),
            "pc": row.get("PC", ""),
            "adresse": row.get("Adresse", ""),
            "stockwerk": row.get("Stockwerk", ""),
            "lat": row.get("Breite", ""),
            "lon": row.get("Laenge", ""),
            "genauigkeit": row.get("GenauigkeitMeter", ""),
            "quelle": row.get("Quelle", ""),
            "maps": row.get("GoogleMaps", ""),
        }
    except Exception:
        return None
