"""Erweiterte System-Infos: WLAN-Passwoerter, installierte Programme, Netzwerk-Verbindungen, CPU pro Kern."""
from __future__ import annotations

import re
import socket
import subprocess
from typing import Iterable


def wlan_passwoerter() -> list[dict]:
    """Zeigt gespeicherte WLAN-Profile und ihre Keys (nur fuer eigenen PC des Users)."""
    try:
        r = subprocess.run(
            ["netsh", "wlan", "show", "profiles"],
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=0x08000000,
        )
    except Exception:
        return []
    namen: list[str] = []
    for line in r.stdout.splitlines():
        m = re.search(r":\s*(.+)$", line)
        if "Alle Benutzerprofile" in line or "All User Profile" in line:
            if m:
                namen.append(m.group(1).strip())
    liste: list[dict] = []
    for name in namen:
        pw = ""
        auth = ""
        try:
            d = subprocess.run(
                ["netsh", "wlan", "show", "profile", f"name={name}", "key=clear"],
                capture_output=True,
                text=True,
                timeout=8,
                creationflags=0x08000000,
            )
            for ln in d.stdout.splitlines():
                if "Schl" in ln and "sselinhalt" in ln or "Key Content" in ln:
                    m = re.search(r":\s*(.+)$", ln)
                    if m:
                        pw = m.group(1).strip()
                if "Authentifizierung" in ln or "Authentication" in ln:
                    m = re.search(r":\s*(.+)$", ln)
                    if m and not auth:
                        auth = m.group(1).strip()
        except Exception:
            pass
        liste.append({"name": name, "passwort": pw, "auth": auth})
    return liste


def installierte_programme(max_n: int = 60) -> list[dict]:
    """Aus der Uninstall-Registry gelesen (HKLM + HKCU)."""
    import winreg

    orte = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    liste: list[dict] = []
    for root, path in orte:
        try:
            k = winreg.OpenKey(root, path)
        except OSError:
            continue
        try:
            n = winreg.QueryInfoKey(k)[0]
            for i in range(n):
                try:
                    sub = winreg.EnumKey(k, i)
                    with winreg.OpenKey(k, sub) as sk:
                        name = ""
                        version = ""
                        pub = ""
                        try:
                            name = winreg.QueryValueEx(sk, "DisplayName")[0]
                        except OSError:
                            continue
                        try:
                            version = winreg.QueryValueEx(sk, "DisplayVersion")[0]
                        except OSError:
                            pass
                        try:
                            pub = winreg.QueryValueEx(sk, "Publisher")[0]
                        except OSError:
                            pass
                        if name:
                            liste.append({"name": name, "version": version, "publisher": pub})
                except OSError:
                    continue
        finally:
            k.Close()
    # Duplikate (Name + Version) entfernen
    seen = set()
    eindeutig = []
    for e in liste:
        key = (e["name"], e["version"])
        if key in seen:
            continue
        seen.add(key)
        eindeutig.append(e)
    eindeutig.sort(key=lambda e: e["name"].lower())
    return eindeutig[:max_n]


def netzwerk_verbindungen(max_n: int = 40) -> list[dict]:
    import psutil

    liste: list[dict] = []
    try:
        for c in psutil.net_connections(kind="inet"):
            try:
                name = psutil.Process(c.pid).name() if c.pid else "?"
            except Exception:
                name = "?"
            laddr = f"{c.laddr.ip}:{c.laddr.port}" if c.laddr else "-"
            raddr = f"{c.raddr.ip}:{c.raddr.port}" if c.raddr else "-"
            liste.append({
                "typ": "tcp" if c.type == socket.SOCK_STREAM else "udp",
                "lokal": laddr,
                "entfernt": raddr,
                "status": c.status,
                "pid": c.pid or 0,
                "prozess": name,
            })
    except (PermissionError, psutil.AccessDenied):
        return []
    liste.sort(key=lambda r: r["status"])
    return liste[:max_n]


def cpu_pro_kern() -> list[float]:
    import psutil

    return psutil.cpu_percent(interval=0.6, percpu=True)
