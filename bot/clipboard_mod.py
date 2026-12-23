"""Zwischenablage lesen/schreiben via pywin32."""
from __future__ import annotations


def lesen() -> str:
    import win32clipboard  # type: ignore[import-untyped]

    try:
        win32clipboard.OpenClipboard()
    except Exception:
        return ""
    try:
        if win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT):
            data = win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
            return data or ""
        if win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_TEXT):
            data = win32clipboard.GetClipboardData(win32clipboard.CF_TEXT)
            return (data or b"").decode("utf-8", errors="replace")
        return ""
    finally:
        win32clipboard.CloseClipboard()


def schreiben(text: str) -> None:
    import win32clipboard  # type: ignore[import-untyped]

    win32clipboard.OpenClipboard()
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32clipboard.CF_UNICODETEXT, text)
    finally:
        win32clipboard.CloseClipboard()
