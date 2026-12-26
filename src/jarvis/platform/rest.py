"""Locking the PC, sending it to sleep, turning it off, and whether it is locked."""

from __future__ import annotations

import ctypes
import os
import subprocess
from ctypes import wintypes
from pathlib import Path

from jarvis.pc import PcError

_THIS_SESSION, _INFO_EX, _LOCKED = 0xFFFFFFFF, 25, 0
_TIMEOUT_S = 20
_TO_ALL, _SYSTEM_COMMAND, _MONITOR, _OFF = 0xFFFF, 0x0112, 0xF170, 2


class _SessionInfo(ctypes.Structure):
    """The beginning of WTSINFOEXW."""

    _fields_ = (
        ("level", wintypes.DWORD),
        ("aligned", wintypes.DWORD),
        ("session", wintypes.DWORD),
        ("state", ctypes.c_int),
        ("flags", wintypes.DWORD),
    )


_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
_wtsapi32 = ctypes.WinDLL("wtsapi32", use_last_error=True)
_wtsapi32.WTSQuerySessionInformationW.argtypes = (
    wintypes.HANDLE,
    wintypes.DWORD,
    ctypes.c_int,
    ctypes.c_void_p,
    ctypes.POINTER(wintypes.DWORD),
)
_wtsapi32.WTSFreeMemory.argtypes = (ctypes.c_void_p,)
_powrprof = ctypes.WinDLL("powrprof", use_last_error=True)
_powrprof.SetSuspendState.argtypes = (wintypes.BOOLEAN,) * 3
_powrprof.SetSuspendState.restype = wintypes.BOOLEAN
_powrprof.IsPwrSuspendAllowed.restype = wintypes.BOOLEAN


def lock() -> None:
    if not _user32.LockWorkStation():
        raise PcError("Windows did not lock the PC.")


def sleep() -> None:
    """Returns when the PC wakes up. A newer laptop has no other sleep than with its screen off."""
    if not _powrprof.IsPwrSuspendAllowed():
        _user32.PostMessageW(_TO_ALL, _SYSTEM_COMMAND, _MONITOR, _OFF)
    elif not _powrprof.SetSuspendState(False, False, False):
        raise PcError("Windows did not go to sleep.")


def shut_down(*, restart: bool) -> None:
    """At once, and without force: with a wait, Windows would close programs with unsaved work."""
    program = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "shutdown.exe"
    try:
        subprocess.run(  # noqa: S603 - a fixed command by its full path
            [str(program), "/r" if restart else "/s", "/t", "0"],
            check=True,
            capture_output=True,
            timeout=_TIMEOUT_S,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise PcError("Windows did not turn the PC off.") from exc


def locked() -> bool:
    """Whether the user has to sign in again. Windows asking for an administrator is not that."""
    found, size = ctypes.POINTER(_SessionInfo)(), wintypes.DWORD()
    if not _wtsapi32.WTSQuerySessionInformationW(
        None, _THIS_SESSION, _INFO_EX, ctypes.byref(found), ctypes.byref(size)
    ):
        return False
    try:
        return found.contents.flags == _LOCKED
    finally:
        _wtsapi32.WTSFreeMemory(found)
