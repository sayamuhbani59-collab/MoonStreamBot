"""Windows-Benachrichtigungen und TTS ohne extra Dependencies (via PowerShell)."""
from __future__ import annotations

import subprocess


def toast(titel: str, text: str) -> None:
    """Windows 10/11 Toast via BurntToast fallback -> msg.exe."""
    script = (
        "Add-Type -AssemblyName System.Windows.Forms;"
        "$ni = New-Object System.Windows.Forms.NotifyIcon;"
        "$ni.Icon = [System.Drawing.SystemIcons]::Information;"
        "$ni.Visible = $true;"
        f"$ni.ShowBalloonTip(5000, {_ps_str(titel)}, {_ps_str(text)}, 'Info');"
        "Start-Sleep -Seconds 6;"
        "$ni.Dispose()"
    )
    subprocess.Popen(
        ["powershell.exe", "-NoProfile", "-WindowStyle", "Hidden", "-Command", script],
        creationflags=0x08000000,
        close_fds=True,
    )


def sprich(text: str, geschwindigkeit: int = 0) -> None:
    """System-TTS (Microsoft SAPI). Geschwindigkeit -10..10."""
    text_safe = _ps_str(text)
    script = (
        "Add-Type -AssemblyName System.Speech;"
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
        f"$s.Rate = {int(geschwindigkeit)};"
        f"$s.Speak({text_safe})"
    )
    subprocess.Popen(
        ["powershell.exe", "-NoProfile", "-WindowStyle", "Hidden", "-Command", script],
        creationflags=0x08000000,
        close_fds=True,
    )


def _ps_str(s: str) -> str:
    """Als sicheres PowerShell-Literal escapen."""
    return "'" + s.replace("'", "''") + "'"
