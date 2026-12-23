"""Keyboard-/Maus-Simulation + Lautstaerke + Wallpaper + Bildschirm aus."""
from __future__ import annotations

import ctypes
import os
import time
from ctypes import wintypes
from pathlib import Path


# ----- SendInput (Keyboard/Maus) -----
PUL = ctypes.POINTER(ctypes.c_ulong)


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", PUL),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", PUL),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class INPUT_UNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", INPUT_UNION)]


INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_ABSOLUTE = 0x8000

VK_MAP = {
    "ctrl": 0x11, "control": 0x11, "strg": 0x11,
    "alt": 0x12, "shift": 0x10, "umschalt": 0x10,
    "win": 0x5B, "windows": 0x5B, "lwin": 0x5B,
    "enter": 0x0D, "return": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B,
    "backspace": 0x08, "space": 0x20, "spacebar": 0x20, "leertaste": 0x20,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
    "ins": 0x2D, "insert": 0x2D, "del": 0x2E, "delete": 0x2E,
    "f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73, "f5": 0x74, "f6": 0x75,
    "f7": 0x76, "f8": 0x77, "f9": 0x78, "f10": 0x79, "f11": 0x7A, "f12": 0x7B,
    "volume_up": 0xAF, "volume_down": 0xAE, "volume_mute": 0xAD,
    "media_play_pause": 0xB3, "media_next": 0xB0, "media_prev": 0xB1,
}


def _send_input(ips: list[INPUT]) -> None:
    arr = (INPUT * len(ips))(*ips)
    ctypes.windll.user32.SendInput(len(ips), arr, ctypes.sizeof(INPUT))


def tippen(text: str, verzoegerung_ms: int = 5) -> None:
    for ch in text:
        down = INPUT(type=INPUT_KEYBOARD, u=INPUT_UNION(ki=KEYBDINPUT(
            wVk=0, wScan=ord(ch), dwFlags=KEYEVENTF_UNICODE, time=0, dwExtraInfo=None)))
        up = INPUT(type=INPUT_KEYBOARD, u=INPUT_UNION(ki=KEYBDINPUT(
            wVk=0, wScan=ord(ch), dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, time=0, dwExtraInfo=None)))
        _send_input([down, up])
        if verzoegerung_ms:
            time.sleep(verzoegerung_ms / 1000.0)


def taste_druecken(taste: str) -> None:
    vk = VK_MAP.get(taste.lower())
    if vk is None and len(taste) == 1:
        vk = ord(taste.upper())
    if vk is None:
        raise ValueError(f"Unbekannte Taste: {taste}")
    down = INPUT(type=INPUT_KEYBOARD, u=INPUT_UNION(ki=KEYBDINPUT(wVk=vk, wScan=0, dwFlags=0, time=0, dwExtraInfo=None)))
    up = INPUT(type=INPUT_KEYBOARD, u=INPUT_UNION(ki=KEYBDINPUT(wVk=vk, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=None)))
    _send_input([down, up])


def tastenkombi(keys_str: str) -> None:
    """Beispiele: 'ctrl+c', 'alt+tab', 'win+r', 'ctrl+shift+esc'."""
    teile = [t.strip() for t in keys_str.split("+") if t.strip()]
    vks = []
    for t in teile:
        vk = VK_MAP.get(t.lower())
        if vk is None and len(t) == 1:
            vk = ord(t.upper())
        if vk is None:
            raise ValueError(f"Unbekannte Taste: {t}")
        vks.append(vk)
    downs = [INPUT(type=INPUT_KEYBOARD, u=INPUT_UNION(ki=KEYBDINPUT(wVk=v, wScan=0, dwFlags=0, time=0, dwExtraInfo=None))) for v in vks]
    ups = [INPUT(type=INPUT_KEYBOARD, u=INPUT_UNION(ki=KEYBDINPUT(wVk=v, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=None))) for v in reversed(vks)]
    _send_input(downs + ups)


def maus_position() -> tuple[int, int]:
    class POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    p = POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def maus_bewegen(x: int, y: int) -> None:
    ctypes.windll.user32.SetCursorPos(int(x), int(y))


def maus_klick(taste: str = "links", doppelt: bool = False) -> None:
    taste = taste.lower()
    down, up = MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP
    if taste in {"rechts", "right"}:
        down, up = MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP
    elif taste in {"mitte", "middle"}:
        down, up = MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP
    seq = [
        INPUT(type=INPUT_MOUSE, u=INPUT_UNION(mi=MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=down, time=0, dwExtraInfo=None))),
        INPUT(type=INPUT_MOUSE, u=INPUT_UNION(mi=MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=up, time=0, dwExtraInfo=None))),
    ]
    _send_input(seq)
    if doppelt:
        time.sleep(0.08)
        _send_input(seq)


def maus_scroll(delta: int) -> None:
    """delta positiv = hoch, negativ = runter (120 Einheiten = 1 Click)."""
    _send_input([INPUT(type=INPUT_MOUSE, u=INPUT_UNION(
        mi=MOUSEINPUT(dx=0, dy=0, mouseData=int(delta), dwFlags=MOUSEEVENTF_WHEEL, time=0, dwExtraInfo=None)))])


# ----- Lautstaerke (pycaw neue API) -----
def _speakers_volume():
    import comtypes
    from pycaw.pycaw import AudioUtilities  # type: ignore

    comtypes.CoInitialize()
    return AudioUtilities.GetSpeakers().EndpointVolume


def lautstaerke_setzen(prozent: int) -> None:
    prozent = max(0, min(100, int(prozent)))
    vol = _speakers_volume()
    try:
        vol.SetMasterVolumeLevelScalar(prozent / 100.0, None)
    finally:
        import comtypes
        comtypes.CoUninitialize()


def lautstaerke_lesen() -> int:
    vol = _speakers_volume()
    try:
        return int(round(float(vol.GetMasterVolumeLevelScalar()) * 100))
    finally:
        import comtypes
        comtypes.CoUninitialize()


def stumm_setzen(stumm: bool) -> None:
    vol = _speakers_volume()
    try:
        vol.SetMute(1 if stumm else 0, None)
    finally:
        import comtypes
        comtypes.CoUninitialize()


def stumm_lesen() -> bool:
    vol = _speakers_volume()
    try:
        return bool(vol.GetMute())
    finally:
        import comtypes
        comtypes.CoUninitialize()


# ----- Wallpaper -----
def wallpaper_setzen(pfad: str) -> bool:
    p = Path(os.path.expandvars(os.path.expanduser(pfad))).resolve()
    if not p.exists() or not p.is_file():
        raise FileNotFoundError(f"Bild nicht gefunden: {p}")
    SPI_SETDESKWALLPAPER = 20
    SPIF_UPDATEINIFILE = 0x01
    SPIF_SENDCHANGE = 0x02
    r = ctypes.windll.user32.SystemParametersInfoW(
        SPI_SETDESKWALLPAPER, 0, str(p), SPIF_UPDATEINIFILE | SPIF_SENDCHANGE
    )
    return bool(r)


# ----- Bildschirm an/aus -----
def bildschirm_aus() -> None:
    HWND_BROADCAST = 0xFFFF
    WM_SYSCOMMAND = 0x0112
    SC_MONITORPOWER = 0xF170
    ctypes.windll.user32.SendMessageW(HWND_BROADCAST, WM_SYSCOMMAND, SC_MONITORPOWER, 2)


def bildschirm_an() -> None:
    # Maus kurz bewegen weckt den Monitor
    x, y = maus_position()
    ctypes.windll.user32.SetCursorPos(x + 1, y)
    ctypes.windll.user32.SetCursorPos(x, y)
