"""Jarvis with administrator rights, if the user wants it (ADR-0051).

A task that Windows runs at login with the user's highest rights. Setting it up and removing it
takes administrator rights itself, so Windows asks once each time; after that it never does.
"""

from __future__ import annotations

import base64
import ctypes
import os
import subprocess
from pathlib import Path

NAME = "Jarvis"
_TIMEOUT_S = 180  # the user may take a while to find Windows' question
_STOP = "$ErrorActionPreference = 'Stop'; "
_ON = (
    "$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name; "
    "if ($user -ne {user}) {{ exit 5 }}; "  # another administrator's password was typed
    "$action = New-ScheduledTaskAction -Execute {program} -Argument {arguments}; "
    "$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user; "
    "$who = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Highest; "
    "$set = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries "
    "-ExecutionTimeLimit ([TimeSpan]::Zero) -Priority 5; "
    "Register-ScheduledTask -TaskName {name} -Action $action -Trigger $trigger -Principal $who "
    "-Settings $set -Force | Out-Null"
)
_OFF = "Unregister-ScheduledTask -TaskName {name} -Confirm:$false"


class AdminError(Exception):
    """It was not set up. The message is fit to show the user."""


def is_admin() -> bool:
    return bool(ctypes.windll.shell32.IsUserAnAdmin())


def is_on() -> bool:
    """Whether Windows starts Jarvis with administrator rights."""
    done = subprocess.run(  # noqa: S603 - a fixed command by its full path
        [str(_system() / "schtasks.exe"), "/query", "/tn", NAME],
        capture_output=True,
        check=False,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return done.returncode == 0


def turn_on(program: Path, arguments: str) -> None:
    _as_admin(on_script(program, arguments, _user()))


def turn_off() -> None:
    _as_admin(_STOP + _OFF.format(name=_quoted(NAME)))


def on_script(program: Path, arguments: str, user: str) -> str:
    return _STOP + _ON.format(
        user=_quoted(user),
        program=_quoted(str(program)),
        arguments=_quoted(arguments),
        name=_quoted(NAME),
    )


def _as_admin(script: str) -> None:
    """Windows shows its question, and nothing happens if the user says no."""
    coded = base64.b64encode(script.encode("utf-16-le")).decode()
    powershell = _quoted(str(_system() / "WindowsPowerShell" / "v1.0" / "powershell.exe"))
    outer = (
        f"{_STOP}$done = Start-Process {powershell} -Verb RunAs -Wait -PassThru -WindowStyle Hidden"
        f" -ArgumentList '-NoProfile -NonInteractive -EncodedCommand {coded}'; exit $done.ExitCode"
    )
    try:
        done = subprocess.run(  # noqa: S603 - a fixed command by its full path
            [powershell.strip("'"), "-NoProfile", "-NonInteractive", "-Command", outer],
            capture_output=True,
            timeout=_TIMEOUT_S,
            check=False,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise AdminError("Windows did not answer.") from exc
    if done.returncode:
        raise AdminError("Not done: Windows needs your Yes to its question, from your own account.")


def _user() -> str:
    return f"{os.environ.get('USERDOMAIN', '')}\\{os.environ.get('USERNAME', '')}"


def _quoted(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _system() -> Path:
    return Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"
