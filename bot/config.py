"""Verschluesselte Token-Verwaltung via Windows DPAPI.

DPAPI (CryptProtectData) verschluesselt so, dass NUR der aktuell angemeldete
Windows-Benutzer auf diesem PC wieder entschluesseln kann. Niemand sonst, auch
nicht mit Zugriff auf die Bot-Dateien.
"""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Optional

try:
    import win32crypt  # type: ignore[import-untyped]
except Exception:  # pragma: no cover
    win32crypt = None  # type: ignore[assignment]

from .paths import runtime_root

ENTROPY = b"MoonStreamBot/v1/token"


def _config_path() -> Path:
    return runtime_root() / "bot_konfig.json"


def _encrypt(plaintext: str) -> str:
    if win32crypt is None:
        raise RuntimeError("DPAPI (pywin32) nicht verfuegbar - nur Windows unterstuetzt.")
    raw = plaintext.encode("utf-8")
    blob = win32crypt.CryptProtectData(raw, None, ENTROPY, None, None, 0)
    return base64.b64encode(blob).decode("ascii")


def _decrypt(encoded: str) -> str:
    if win32crypt is None:
        raise RuntimeError("DPAPI (pywin32) nicht verfuegbar.")
    blob = base64.b64decode(encoded.encode("ascii"))
    _desc, data = win32crypt.CryptUnprotectData(blob, ENTROPY, None, None, 0)
    return data.decode("utf-8")


def load_config() -> dict:
    p = _config_path()
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_config(cfg: dict) -> None:
    p = _config_path()
    p.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    # Als "Nur Lesen fuer anderen User" markieren (best effort - DPAPI schuetzt den Inhalt).
    try:
        os.chmod(p, 0o600)
    except Exception:
        pass


def get_token() -> Optional[str]:
    cfg = load_config()
    enc = cfg.get("token_enc")
    if not enc:
        return None
    try:
        return _decrypt(enc)
    except Exception:
        return None


def set_token(token: str) -> None:
    cfg = load_config()
    cfg["token_enc"] = _encrypt(token)
    save_config(cfg)


def get_guild_id() -> Optional[int]:
    cfg = load_config()
    v = cfg.get("guild_id")
    if v is None:
        return None
    try:
        return int(v)
    except Exception:
        return None


def set_guild_id(gid: int) -> None:
    cfg = load_config()
    cfg["guild_id"] = int(gid)
    save_config(cfg)


def get_channel_id() -> Optional[int]:
    cfg = load_config()
    v = cfg.get("channel_id")
    try:
        return int(v) if v else None
    except Exception:
        return None


def set_channel_id(cid: Optional[int]) -> None:
    cfg = load_config()
    if cid is None:
        cfg.pop("channel_id", None)
    else:
        cfg["channel_id"] = int(cid)
    save_config(cfg)


# ---------- Auto-Update ----------
def get_update_repo() -> Optional[str]:
    v = load_config().get("update_repo")
    return v.strip() if isinstance(v, str) and v.strip() else None


def set_update_repo(repo: Optional[str]) -> None:
    cfg = load_config()
    if repo is None or not repo.strip():
        cfg.pop("update_repo", None)
    else:
        cfg["update_repo"] = repo.strip()
    save_config(cfg)


def get_update_check_minuten() -> int:
    try:
        return int(load_config().get("update_check_minuten", 60))
    except Exception:
        return 60


def set_update_check_minuten(n: int) -> None:
    cfg = load_config()
    cfg["update_check_minuten"] = max(5, int(n))
    save_config(cfg)


def get_update_auto_install() -> bool:
    return bool(load_config().get("update_auto_install", True))


def set_update_auto_install(an: bool) -> None:
    cfg = load_config()
    cfg["update_auto_install"] = bool(an)
    save_config(cfg)


def get_update_kanal() -> Optional[int]:
    v = load_config().get("update_kanal_id")
    try:
        return int(v) if v else None
    except Exception:
        return None


def set_update_kanal(cid: Optional[int]) -> None:
    cfg = load_config()
    if cid is None:
        cfg.pop("update_kanal_id", None)
    else:
        cfg["update_kanal_id"] = int(cid)
    save_config(cfg)
