"""Windows-Dienste (Services): Status, starten, stoppen."""
from __future__ import annotations

import subprocess


def _run_ps(cmd: str, timeout: int = 15) -> tuple[int, str, str]:
    # UTF-8 fuer PowerShell-Ausgabe erzwingen, sonst scheitert .decode() bei
    # Umlauten in Dienst-/Programmnamen und stdout wird None.
    full = f"$OutputEncoding = [Console]::OutputEncoding = [Text.Encoding]::UTF8; {cmd}"
    r = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", full],
        capture_output=True,
        timeout=timeout,
        creationflags=0x08000000,
        encoding="utf-8",
        errors="replace",
    )
    return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()


def status(name: str) -> dict | None:
    code, out, _err = _run_ps(
        f"Get-Service -Name '{name}' -ErrorAction SilentlyContinue | "
        "Select-Object Name,DisplayName,Status,StartType | ConvertTo-Json -Compress"
    )
    if code != 0 or not out:
        return None
    import json

    try:
        return json.loads(out)
    except Exception:
        return None


def start(name: str) -> tuple[bool, str]:
    code, out, err = _run_ps(f"Start-Service -Name '{name}' -ErrorAction Stop")
    if code == 0:
        return True, f"Dienst {name} gestartet."
    return False, (err or out or "unbekannter Fehler")


def stop(name: str) -> tuple[bool, str]:
    code, out, err = _run_ps(f"Stop-Service -Name '{name}' -Force -ErrorAction Stop")
    if code == 0:
        return True, f"Dienst {name} gestoppt."
    return False, (err or out or "unbekannter Fehler")


def liste_laufend(max_n: int = 30) -> list[dict]:
    code, out, _err = _run_ps(
        "Get-Service | Where-Object { $_.Status -eq 'Running' } | "
        "Select-Object Name,DisplayName,StartType | ConvertTo-Json -Compress"
    )
    if code != 0 or not out:
        return []
    import json

    try:
        data = json.loads(out)
    except Exception:
        return []
    if isinstance(data, dict):
        data = [data]
    return data[:max_n]
