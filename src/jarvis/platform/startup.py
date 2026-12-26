"""Starting Jarvis with Windows and from the Start menu, for this user only (ADR-0039).

With Windows: a value in the user's own "Run" key, which Task Manager shows under Startup apps. In
the Start menu: a shortcut. Both start Jarvis without a terminal.
"""

from __future__ import annotations

import os
import subprocess
import sys
import winreg
from collections.abc import Mapping
from pathlib import Path

NAME = "Jarvis"
MODULE = "jarvis.windowless"
AT_LOGIN = "--at-login"
_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
_MAX_COMMAND = 260  # Windows ignores longer ones
_TIMEOUT_S = 20

# What differs comes in as environment variables, so that a path is never read as a command.
_SHORTCUT = (
    "$ErrorActionPreference = 'Stop'; "
    "$link = (New-Object -ComObject WScript.Shell).CreateShortcut($env:JARVIS_LINK); "
    "$link.TargetPath = $env:JARVIS_PROGRAM; "
    "$link.Arguments = $env:JARVIS_ARGUMENTS; "
    "$link.WorkingDirectory = $env:USERPROFILE; "
    "$link.IconLocation = $env:JARVIS_ICON; "
    "$link.Description = 'Your voice assistant'; "
    "$link.Save()"
)


class StartupError(Exception):
    """It was not set up. The message is fit to show the user."""


def program() -> Path:
    """Python without a terminal, from the environment this one runs in.

    uv's own pythonw.exe opens a console, and Jarvis ends when the user closes that. Python brings
    a starter for environments that opens none: `turn_on` puts a copy beside it.
    """
    beside = Path(sys.executable)
    return beside.with_name("pythonw.exe" if _starter() is None else "jarvisw.exe")


def _starter() -> Path | None:
    if sys.prefix == sys.base_prefix:  # no environment: its pythonw.exe is Python's own
        return None
    folder = Path(sys.base_prefix) / "Lib" / "venv" / "scripts" / "nt"
    names = ("pythonw.exe", "venvwlauncher.exe")  # before and since Python 3.13
    return next((folder / name for name in names if (folder / name).is_file()), None)


def _put_program() -> None:
    starter = _starter()
    if starter is not None:
        wanted = starter.read_bytes()
        if not program().is_file() or program().read_bytes() != wanted:  # it may be running
            program().write_bytes(wanted)


def arguments(*more: str) -> str:
    # -I: nothing in the current folder can pose as a part of Python or of Jarvis
    return " ".join(("-I", "-m", MODULE, *more))


def shortcut_path(environ: Mapping[str, str] = os.environ) -> Path:
    base = environ.get("APPDATA")
    if not base:
        raise StartupError("Windows does not say where the Start menu is.")
    return Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / f"{NAME}.lnk"


def turn_on(icon: Path, *, run_key: str = _RUN, at_login: bool = True) -> None:
    """Not `at_login`: only the Start menu; a task of admin.py starts it at login."""
    command = f'"{program()}" {arguments(AT_LOGIN)}'
    try:
        _put_program()
    except OSError as exc:
        raise StartupError(f"{program()} cannot be written: {exc.strerror}.") from exc
    if not program().is_file():
        raise StartupError(f"{program()} is missing.")
    if len(command) > _MAX_COMMAND:
        raise StartupError(f"The path of this folder is too long for Windows: {program()}")
    _make_shortcut(shortcut_path(), icon)
    if not at_login:
        _forget(run_key)
        return
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, run_key) as key:
            winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, command)
    except OSError as exc:
        raise StartupError(f"Windows did not save it: {exc.strerror}.") from exc


def turn_off(*, run_key: str = _RUN) -> None:
    _forget(run_key)
    try:
        shortcut_path().unlink(missing_ok=True)
    except OSError as exc:
        raise StartupError(f"The Start menu entry is still there: {exc.strerror}.") from exc


def _forget(run_key: str) -> None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, run_key, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, NAME)
    except FileNotFoundError:
        pass  # it was off
    except OSError as exc:
        raise StartupError(f"Windows did not remove it: {exc.strerror}.") from exc


def command_at_login(*, run_key: str = _RUN) -> str | None:
    """What Windows starts, or None. Another copy of Jarvis may have put it there."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, run_key) as key:
            return str(winreg.QueryValueEx(key, NAME)[0])
    except OSError:
        return None


def _make_shortcut(link: Path, icon: Path) -> None:
    system = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"
    powershell = system / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    told = {
        "JARVIS_LINK": str(link),
        "JARVIS_PROGRAM": str(program()),
        "JARVIS_ARGUMENTS": arguments(),
        "JARVIS_ICON": str(icon),
    }
    try:
        subprocess.run(  # noqa: S603 - a fixed command by its full path
            [str(powershell), "-NoProfile", "-NonInteractive", "-Command", _SHORTCUT],
            env={**os.environ, **told},
            capture_output=True,
            timeout=_TIMEOUT_S,
            check=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise StartupError("Windows did not make the Start menu entry.") from exc
