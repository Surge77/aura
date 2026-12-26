"""Finding and opening the user's Chrome."""

from __future__ import annotations

import os
import subprocess
import time
import winreg
from collections.abc import Mapping
from pathlib import Path

from jarvis.pc import PcError
from jarvis.platform import top_windows
from jarvis.platform.shell import start

_PATHS = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe"
_ENVIRONMENT = "Environment"
_PROFILE = "Default"
_OPENS_S = 15.0
EXTENSION = "mmlmfjhmonkocbjadbfplnigmagldckm"  # Microsoft's Playwright Extension


def program() -> Path:
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, _PATHS) as key:
                path = Path(str(winreg.QueryValueEx(key, "")[0]))
        except OSError:
            continue
        if path.is_file():
            return path
    raise PcError("Chrome is not installed.")


def is_open() -> bool:
    return any(window.program.casefold() == "chrome" for window in top_windows.open_windows())


def open_if_closed(*, within_s: float = _OPENS_S) -> None:
    """PcError if there is no Chrome, or it does not open."""
    if is_open():
        return
    start(str(program()))
    end = time.monotonic() + within_s
    while not is_open():
        if time.monotonic() > end:
            raise PcError("Chrome does not open.")
        time.sleep(0.2)


def show(address: str) -> None:
    """In the profile with the extension. For addresses of Jarvis's own, like the extension's page,
    which Windows would not open."""
    subprocess.Popen([str(program()), f"--profile-directory={_PROFILE}", address])  # noqa: S603


def has_extension(environ: Mapping[str, str] = os.environ) -> bool:
    """In the profile that Chrome calls the default one: the server looks only there."""
    data = Path(environ.get("LOCALAPPDATA", "")) / "Google" / "Chrome" / "User Data"
    return (data / _PROFILE / "Extensions" / EXTENSION).is_dir()


def saved_variable(name: str, *, key: str = _ENVIRONMENT) -> str | None:
    """Also if this program was started from a window that is older than the variable."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as opened:
            return str(winreg.QueryValueEx(opened, name)[0])
    except OSError:
        return None


def save_variable(name: str, value: str, *, key: str = _ENVIRONMENT) -> None:
    """In the user's own environment: programs that start from now on see it."""
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as opened:
        winreg.SetValueEx(opened, name, 0, winreg.REG_SZ, value)
