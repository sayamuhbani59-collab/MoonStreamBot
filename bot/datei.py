"""Datei-Browser: Ordner listen, Datei herunterladen, Groesse berechnen."""
from __future__ import annotations

import os
from pathlib import Path


def _pfad(pfad: str) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(pfad))).resolve()


def ordner(pfad: str, max_n: int = 60) -> list[dict]:
    p = _pfad(pfad)
    if not p.exists():
        raise FileNotFoundError(f"Pfad nicht gefunden: {p}")
    if not p.is_dir():
        raise NotADirectoryError(f"Kein Ordner: {p}")
    liste: list[dict] = []
    for entry in sorted(p.iterdir(), key=lambda e: (not e.is_dir(), e.name.lower())):
        try:
            st = entry.stat()
            liste.append({
                "name": entry.name,
                "typ": "Ordner" if entry.is_dir() else "Datei",
                "groesse_mb": round(st.st_size / 1024**2, 2) if entry.is_file() else None,
                "geaendert": st.st_mtime,
            })
        except Exception:
            continue
        if len(liste) >= max_n:
            break
    return liste


def datei(pfad: str) -> Path:
    p = _pfad(pfad)
    if not p.exists():
        raise FileNotFoundError(f"Pfad nicht gefunden: {p}")
    if not p.is_file():
        raise IsADirectoryError(f"Kein Datei-Pfad: {p}")
    return p


def groesse(pfad: str) -> dict:
    p = _pfad(pfad)
    if not p.exists():
        raise FileNotFoundError(f"Pfad nicht gefunden: {p}")
    if p.is_file():
        return {"pfad": str(p), "groesse_mb": round(p.stat().st_size / 1024**2, 2), "dateien": 1, "ordner": 0}
    gesamt = 0
    dateien = 0
    ordner_n = 0
    for root, dirs, files in os.walk(p):
        ordner_n += len(dirs)
        for f in files:
            try:
                gesamt += (Path(root) / f).stat().st_size
                dateien += 1
            except Exception:
                continue
    return {"pfad": str(p), "groesse_mb": round(gesamt / 1024**2, 2), "dateien": dateien, "ordner": ordner_n}
