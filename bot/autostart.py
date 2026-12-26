"""Start the bot at Windows login.

Uses a Scheduled Task with "Run with highest privileges: off" and an
XML definition that sets Hidden=true in the Settings section so the
launched process truly has no visible window at login time.

A simple HKCU\\...\\Run entry briefly flashes a command window; Scheduled
Tasks launched as Hidden do not. No admin needed - the task is created
under the current user's credentials.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

_TASK_NAME = "MoonStreamBot"
_CREATE_NO_WINDOW = 0x08000000


def _own_exe() -> Path:
    return Path(sys.executable).resolve()


def _launch_target(explicit: str | None = None) -> tuple[str, str]:
    """Return (program, args) that should run at login.

    When an explicit path is passed (e.g. the BAT launcher), that is used;
    otherwise falls back to the current executable (packaged EXE, or
    python.exe in dev mode).
    """
    if explicit:
        p = Path(explicit).resolve()
        return str(p), ""
    exe = _own_exe()
    return str(exe), ""


def _run(*args: str, timeout: int = 15) -> tuple[int, str]:
    try:
        p = subprocess.run(
            list(args),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=_CREATE_NO_WINDOW,
        )
        return p.returncode, (p.stdout + p.stderr).strip()
    except Exception as exc:
        return 1, str(exc)


def is_enabled() -> bool:
    code, out = _run("schtasks", "/Query", "/TN", _TASK_NAME)
    return code == 0 and _TASK_NAME in out


def current_path() -> str | None:
    code, out = _run("schtasks", "/Query", "/TN", _TASK_NAME, "/XML")
    if code != 0:
        return None
    # The <Command> tag holds the program path.
    import re
    m = re.search(r"<Command>([^<]+)</Command>", out)
    return m.group(1).strip() if m else None


def enable(target_path: str | None = None) -> str:
    """Create or replace the scheduled task so the bot starts hidden at login.

    Pass target_path to schedule a specific launcher (e.g. the BAT); without
    it, uses the current executable (EXE build or python.exe in dev).
    """
    program, args = _launch_target(target_path)
    user = os.environ.get("USERNAME", "")
    xml = f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.4" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>MoonStreamBot - starts at user login, hidden</Description>
  </RegistrationInfo>
  <Triggers>
    <LogonTrigger>
      <Enabled>true</Enabled>
      <UserId>{user}</UserId>
    </LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>false</AllowHardTerminate>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <IdleSettings>
      <StopOnIdleEnd>false</StopOnIdleEnd>
      <RestartOnIdle>false</RestartOnIdle>
    </IdleSettings>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>true</Hidden>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <WakeToRun>false</WakeToRun>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>7</Priority>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{program}</Command>
      <WorkingDirectory>{os.path.dirname(program)}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
""".replace("<Arguments></Arguments>", "")
    # Write XML as UTF-16 (schtasks requires it) and import.
    tmp = Path(tempfile.gettempdir()) / f"moonstream_task_{os.getpid()}.xml"
    tmp.write_text(xml, encoding="utf-16")
    try:
        _run("schtasks", "/Delete", "/TN", _TASK_NAME, "/F")
        code, out = _run("schtasks", "/Create", "/TN", _TASK_NAME, "/XML", str(tmp), "/F")
        if code != 0:
            raise RuntimeError(f"schtasks failed: {out}")
    finally:
        tmp.unlink(missing_ok=True)
    return program


def disable() -> bool:
    code, _out = _run("schtasks", "/Delete", "/TN", _TASK_NAME, "/F")
    return code == 0
