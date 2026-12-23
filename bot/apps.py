"""Apps schliessen, minimieren, deinstallieren."""
from __future__ import annotations

import ctypes
import subprocess
from ctypes import wintypes


WM_CLOSE = 0x0010


def _enum_sichtbare_fenster() -> list[tuple[int, int, str]]:
    """Rueckgabe: Liste von (hwnd, pid, titel) sichtbarer Top-Level-Fenster mit Titel."""
    user32 = ctypes.windll.user32
    EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    out: list[tuple[int, int, str]] = []

    def _cb(hwnd: int, _lp: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n <= 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        titel = buf.value.strip()
        if not titel:
            return True
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        out.append((int(hwnd), int(pid.value), titel))
        return True

    user32.EnumWindows(EnumWindowsProc(_cb), 0)
    return out


def alle_minimieren() -> None:
    """Dr\u00fcckt Win+D (Zeige-Desktop)."""
    from . import eingabe

    eingabe.tastenkombi("win+d")


def alle_wiederherstellen() -> None:
    """Macht Win+D rueckgaengig (zweites Win+D zeigt wieder alle Fenster)."""
    from . import eingabe

    eingabe.tastenkombi("win+d")


def schliessen_hwnd(hwnd: int) -> bool:
    return bool(ctypes.windll.user32.PostMessageW(hwnd, WM_CLOSE, 0, 0))


def schliessen_pid(pid: int) -> tuple[int, str]:
    """Schickt WM_CLOSE an alle Fenster des PID. Rueckgabe (anzahl, name)."""
    import psutil

    try:
        name = psutil.Process(pid).name()
    except Exception:
        name = "?"
    anzahl = 0
    for hwnd, p, _titel in _enum_sichtbare_fenster():
        if p == pid:
            if schliessen_hwnd(hwnd):
                anzahl += 1
    return anzahl, name


def schliessen_nach_titel(suchstring: str) -> list[dict]:
    """Schliesst alle Fenster, deren Titel `suchstring` (case-insensitive) enthaelt."""
    s = suchstring.lower()
    getroffen: list[dict] = []
    for hwnd, pid, titel in _enum_sichtbare_fenster():
        if s in titel.lower():
            ok = schliessen_hwnd(hwnd)
            getroffen.append({"hwnd": hwnd, "pid": pid, "titel": titel, "ok": ok})
    return getroffen


def alle_sichtbaren_schliessen(ausser_eigenen: bool = True) -> list[dict]:
    """Schliesst ALLE sichtbaren Fenster (ausser Shell / Explorer / Taskleiste / eigenen)."""
    import os

    import psutil

    ignore_prozesse = {"explorer.exe", "searchui.exe", "shellexperiencehost.exe",
                       "startmenuexperiencehost.exe", "widgets.exe", "lockapp.exe",
                       "systemsettings.exe", "textinputhost.exe", "winlogon.exe"}
    eigener_pid = os.getpid() if ausser_eigenen else -1

    getroffen: list[dict] = []
    for hwnd, pid, titel in _enum_sichtbare_fenster():
        if pid == eigener_pid:
            continue
        try:
            name = psutil.Process(pid).name().lower()
        except Exception:
            name = ""
        if name in ignore_prozesse:
            continue
        ok = schliessen_hwnd(hwnd)
        getroffen.append({"hwnd": hwnd, "pid": pid, "prozess": name, "titel": titel, "ok": ok})
    return getroffen


def deinstallieren(name_oder_id: str) -> tuple[bool, str]:
    """Nutzt winget zum Deinstallieren. Fallback: in Registry nach UninstallString suchen."""
    # 1) winget
    try:
        r = subprocess.run(
            ["winget", "uninstall", "--silent", "--accept-source-agreements",
             "--disable-interactivity", name_oder_id],
            capture_output=True, text=True, timeout=120,
            creationflags=0x08000000,
        )
        if r.returncode == 0:
            return True, (r.stdout.strip().splitlines() or ["Deinstalliert."])[-1]
        fehler = (r.stderr or r.stdout or "").strip()
    except FileNotFoundError:
        fehler = "winget nicht verfuegbar"
    except subprocess.TimeoutExpired:
        return False, "winget-Deinstallation Timeout (>120 s)"
    except Exception as exc:
        fehler = str(exc)

    # 2) Registry-Fallback
    uninst = _finde_uninstall_string(name_oder_id)
    if not uninst:
        return False, f"nicht gefunden (winget: {fehler})"
    try:
        r = subprocess.run(uninst, shell=True, capture_output=True, text=True, timeout=180,
                           creationflags=0x08000000)
        if r.returncode in (0, 1641, 3010):
            return True, "Deinstallation gestartet (Registry-Uninstall)."
        return False, (r.stderr or r.stdout or f"exit {r.returncode}").strip()
    except Exception as exc:
        return False, f"Fehler: {exc}"


def _finde_uninstall_string(suchstring: str) -> str | None:
    import winreg

    s = suchstring.lower()
    orte = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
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
                        try:
                            name = winreg.QueryValueEx(sk, "DisplayName")[0]
                        except OSError:
                            continue
                        if s not in name.lower():
                            continue
                        try:
                            u = winreg.QueryValueEx(sk, "QuietUninstallString")[0]
                        except OSError:
                            try:
                                u = winreg.QueryValueEx(sk, "UninstallString")[0]
                            except OSError:
                                continue
                        return u
                except OSError:
                    continue
        finally:
            k.Close()
    return None
