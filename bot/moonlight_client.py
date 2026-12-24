"""Moonlight client helpers.

This PC acts as the viewer: it opens Moonlight-Qt and streams another PC
(running Sunshine). Everything needed to install Moonlight, list paired hosts,
pair a new host, launch a stream and close it.

The Moonlight-Qt portable build is downloaded from GitHub on first use into
%LOCALAPPDATA%/MoonlightPortable so the EXE stays small.
"""
from __future__ import annotations

import os
import re
import subprocess
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Iterable

# Moonlight-Qt portable release asset pattern. Latest release URL:
# https://github.com/moonlight-stream/moonlight-qt/releases/latest
_MOONLIGHT_RELEASE_API = "https://api.github.com/repos/moonlight-stream/moonlight-qt/releases/latest"
_PORTABLE_ASSET_RE = re.compile(r"^MoonlightPortable-x64-[\d.]+\.zip$", re.I)

_DETACHED_PROCESS = 0x00000008
_CREATE_NO_WINDOW = 0x08000000


def _install_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", "")) / "MoonlightPortable"


def find_moonlight_exe() -> Path | None:
    kandidaten: list[Path] = [
        _install_dir() / "Moonlight.exe",
        Path("C:/Program Files/Moonlight Game Streaming/Moonlight.exe"),
        Path("C:/Program Files (x86)/Moonlight Game Streaming/Moonlight.exe"),
    ]
    for p in kandidaten:
        if p.exists():
            return p
    return None


def is_installed() -> bool:
    return find_moonlight_exe() is not None


def install_portable(progress=None) -> Path:
    """Download the latest Moonlight-Qt portable build and unzip it.

    Returns the path to Moonlight.exe. Raises on failure.
    """
    exe = find_moonlight_exe()
    if exe is not None:
        return exe

    target = _install_dir()
    target.mkdir(parents=True, exist_ok=True)

    req = urllib.request.Request(
        _MOONLIGHT_RELEASE_API,
        headers={"User-Agent": "MoonStreamBot", "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        import json as _json
        data = _json.loads(resp.read().decode("utf-8"))

    asset_url = None
    for a in data.get("assets", []):
        if _PORTABLE_ASSET_RE.match(a.get("name", "")):
            asset_url = a.get("browser_download_url")
            break
    if not asset_url:
        raise RuntimeError("No Moonlight portable asset found in the latest release.")

    if progress:
        progress(f"Downloading {asset_url} ...")

    zip_path = target / "_download.zip"
    with urllib.request.urlopen(asset_url, timeout=120) as resp, zip_path.open("wb") as fh:
        while True:
            chunk = resp.read(1024 * 64)
            if not chunk:
                break
            fh.write(chunk)

    if progress:
        progress("Extracting ...")
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(target)
    zip_path.unlink(missing_ok=True)

    exe = find_moonlight_exe()
    if exe is None:
        raise RuntimeError("Download finished but Moonlight.exe is missing.")
    return exe


def list_paired_hosts() -> list[dict]:
    """List hosts Moonlight has paired with. Reads Moonlight's hosts.xml.

    Returns a list of {"name": str, "mac": str, "local_ip": str, "remote_ip": str}.
    Empty list if no pairing yet.
    """
    xml_path = Path(os.environ.get("APPDATA", "")) / "Moonlight Game Streaming Project" / "Moonlight" / "hosts.xml"
    if not xml_path.exists():
        return []
    try:
        import xml.etree.ElementTree as ET
        tree = ET.parse(xml_path)
    except Exception:
        return []
    out: list[dict] = []
    for host in tree.getroot().findall(".//Host"):
        def _t(tag: str) -> str:
            el = host.find(tag)
            return (el.text or "").strip() if el is not None else ""
        name = _t("Hostname") or _t("Name")
        if not name:
            continue
        out.append({
            "name": name,
            "mac": _t("MAC"),
            "local_ip": _t("LocalAddress"),
            "remote_ip": _t("RemoteAddress") or _t("ManualAddress"),
        })
    return out


def _moonlight_cli_args(exe: Path, *args: str) -> list[str]:
    return [str(exe), *args]


def pair(host: str, timeout_s: int = 60) -> tuple[bool, str, str]:
    """Pair this PC with a host. Returns (ok, pin_or_empty, message).

    Launches `Moonlight.exe pair <host>` which prints a 4-digit PIN to stderr
    that must be entered on the host's Sunshine web UI.
    """
    exe = find_moonlight_exe()
    if exe is None:
        return False, "", "Moonlight is not installed. Run /moonlight setup first."
    try:
        proc = subprocess.Popen(
            _moonlight_cli_args(exe, "pair", host),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            creationflags=_CREATE_NO_WINDOW,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError as exc:
        return False, "", f"Could not start Moonlight: {exc}"

    pin = ""
    output: list[str] = []
    end = time.time() + timeout_s
    while time.time() < end:
        line = proc.stdout.readline() if proc.stdout else ""
        if not line:
            if proc.poll() is not None:
                break
            time.sleep(0.1)
            continue
        output.append(line)
        m = re.search(r"\b(\d{4})\b", line)
        if m and not pin:
            pin = m.group(1)
            break
    if not pin:
        try:
            proc.terminate()
        except Exception:
            pass
        return False, "", "Did not get a PIN in time. Is the host reachable?"
    return True, pin, "".join(output).strip() or f"PIN is {pin}"


def start_stream(host: str, app: str = "Desktop") -> tuple[bool, str]:
    """Open Moonlight in streaming mode to <host> and the given app."""
    exe = find_moonlight_exe()
    if exe is None:
        return False, "Moonlight is not installed. Run /moonlight setup first."
    try:
        subprocess.Popen(
            _moonlight_cli_args(exe, "stream", host, app),
            cwd=str(exe.parent),
            creationflags=_DETACHED_PROCESS | _CREATE_NO_WINDOW,
            close_fds=True,
        )
    except OSError as exc:
        return False, f"Could not start stream: {exc}"
    return True, f"Streaming {app} from {host}."


def stop_stream() -> int:
    """Close any running Moonlight processes. Returns how many were killed."""
    import psutil
    killed = 0
    for p in psutil.process_iter(attrs=["name"]):
        try:
            if (p.info["name"] or "").lower() in {"moonlight.exe", "moonlight-qt.exe"}:
                p.terminate()
                killed += 1
        except Exception:
            continue
    return killed


def is_streaming() -> bool:
    import psutil
    for p in psutil.process_iter(attrs=["name"]):
        try:
            if (p.info["name"] or "").lower() in {"moonlight.exe", "moonlight-qt.exe"}:
                return True
        except Exception:
            continue
    return False
