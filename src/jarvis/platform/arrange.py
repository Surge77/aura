"""Bringing a window to the front, and making it small or large."""

from __future__ import annotations

import ctypes
import time
from collections.abc import Sequence
from ctypes import wintypes

from jarvis.pc import PcError, Window

_RESTORE, _MAXIMIZE, _MINIMIZE = 9, 3, 6
_WAIT_S, _LOOK_S = 1.5, 0.02
_MOUSE_EVENT = b"\0" * 40  # an INPUT that moves the mouse by nothing

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.ShowWindowAsync.argtypes = (wintypes.HWND, ctypes.c_int)
_user32.IsIconic.argtypes = (wintypes.HWND,)
_user32.IsZoomed.argtypes = (wintypes.HWND,)
_user32.SetForegroundWindow.argtypes = (wintypes.HWND,)
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.SendInput.argtypes = (wintypes.UINT, ctypes.c_void_p, ctypes.c_int)


def to_front(window: Window) -> None:
    """Returns once it is there."""
    if _user32.IsIconic(window.handle):
        _user32.ShowWindowAsync(window.handle, _RESTORE)
    end = time.monotonic() + _WAIT_S
    while _user32.GetForegroundWindow() != window.handle:
        if time.monotonic() > end:
            raise PcError(f"Windows did not bring {window.app} to the front.")
        # Only the program with the last input may do this, and that is then this one.
        _user32.SendInput(1, _MOUSE_EVENT, len(_MOUSE_EVENT))
        _user32.SetForegroundWindow(window.handle)
        time.sleep(_LOOK_S)


def maximize(window: Window) -> None:
    _show(window, _MAXIMIZE)
    to_front(window)


def minimize(windows: Sequence[Window]) -> None:
    for window in windows:
        _show(window, _MINIMIZE)


def _show(window: Window, how: int) -> None:
    """Without waiting for a program that hangs."""
    if not _user32.ShowWindowAsync(window.handle, how) and ctypes.get_last_error() == 5:
        raise PcError(f"{window.app} runs as administrator, so Jarvis cannot move it.")
