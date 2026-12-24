"""Tailscale helpers.

Tailscale gives both PCs a private IP (100.x.y.z) that works across networks
with no port forwarding. Moonlight then streams over this virtual LAN just
like it would over real Wi-Fi.

This module only wraps the local tailscale.exe CLI - the user still has to
log in interactively once per PC (their Google/Microsoft/GitHub account).
"""
from __future__ import annotations

import json
import os
import subprocess
import urllib.request
from pathlib import Path

_CREATE_NO_WINDOW = 0x08000000


_TAILSCALE_INSTALLER_URL = "https://pkgs.tailscale.com/stable/tailscale-setup-latest-amd64.msi"


def find_tailscale_exe() -> Path | None:
    kandidaten = [
        Path("C:/Program Files/Tailscale/tailscale.exe"),
        Path("C:/Program Files (x86)/Tailscale/tailscale.exe"),
    ]
    for p in kandidaten:
        if p.exists():
            return p
    return None


def is_installed() -> bool:
    return find_tailscale_exe() is not None


def download_installer(target: Path | None = None) -> Path:
    """Download the Tailscale MSI next to the EXE so the user can install it.

    Install itself needs admin, which the bot cannot do silently. The user
    just double-clicks the MSI.
    """
    if target is None:
        target = Path(os.environ.get("USERPROFILE", "")) / "Downloads" / "tailscale-setup.msi"
    target.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(_TAILSCALE_INSTALLER_URL, timeout=120) as resp, target.open("wb") as fh:
        while True:
            chunk = resp.read(1024 * 64)
            if not chunk:
                break
            fh.write(chunk)
    return target


def _run(*args: str, timeout: int = 15) -> tuple[int, str]:
    exe = find_tailscale_exe()
    if exe is None:
        return 127, "tailscale.exe not found"
    try:
        proc = subprocess.run(
            [str(exe), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=_CREATE_NO_WINDOW,
        )
        return proc.returncode, (proc.stdout + proc.stderr).strip()
    except subprocess.TimeoutExpired:
        return 124, "timed out"
    except OSError as exc:
        return 1, str(exc)


def status() -> dict | None:
    """Return the full tailscale status as a dict, or None if not running."""
    code, out = _run("status", "--json")
    if code != 0:
        return None
    try:
        return json.loads(out)
    except Exception:
        return None


def my_ip() -> str | None:
    s = status()
    if not s:
        return None
    for ip in s.get("Self", {}).get("TailscaleIPs", []) or []:
        if ip.count(".") == 3:
            return ip
    return None


def peers() -> list[dict]:
    """List other devices on the tailnet.

    Returns [{"name": str, "host": str, "ip": str, "online": bool, "os": str}].
    """
    s = status()
    if not s:
        return []
    out: list[dict] = []
    for p in (s.get("Peer") or {}).values():
        ips = p.get("TailscaleIPs") or []
        v4 = next((i for i in ips if i.count(".") == 3), "")
        out.append({
            "name": (p.get("DNSName") or p.get("HostName") or "").rstrip("."),
            "host": p.get("HostName") or "",
            "ip": v4,
            "online": bool(p.get("Online")),
            "os": p.get("OS") or "",
        })
    out.sort(key=lambda x: (not x["online"], x["host"].lower()))
    return out
