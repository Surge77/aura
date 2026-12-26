"""The mouse, for a user who has taken the limits off (ADR-0050)."""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes

from jarvis.pc import PcError
from jarvis.platform import screen

_MOUSE = 0
_BUTTONS = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010)}  # down, up
_WHEEL, _WHOLE_NOTCH = 0x0800, 120
_ARRIVES_S = 0.05  # a program sees the pointer come before the button goes down
_BETWEEN_S = 0.02


class _MouseInput(ctypes.Structure):
    _fields_ = (
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("data", ctypes.c_int32),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("extra", ctypes.c_size_t),
    )


class _Input(ctypes.Structure):
    _fields_ = (("type", wintypes.DWORD), ("mouse", _MouseInput))


_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.SendInput.argtypes = (wintypes.UINT, ctypes.c_void_p, ctypes.c_int)
_user32.SendInput.restype = wintypes.UINT
_user32.SetCursorPos.argtypes = (ctypes.c_int, ctypes.c_int)


def click(x: int, y: int, *, button: str = "left", times: int = 1) -> None:
    """At this pixel of the whole desktop."""
    _move(x, y)
    for _ in range(times):
        for flag in _BUTTONS[button]:
            _send(flag)
            time.sleep(_BETWEEN_S)


def scroll(notches: int, x: int, y: int) -> None:
    """Up, or down if negative. What is under the pointer scrolls."""
    _move(x, y)
    for _ in range(abs(notches)):
        _send(_WHEEL, _WHOLE_NOTCH if notches > 0 else -_WHOLE_NOTCH)
        time.sleep(_BETWEEN_S)


def _move(x: int, y: int) -> None:
    with screen.real_pixels():
        if not _user32.SetCursorPos(x, y):
            raise PcError("Windows did not let Jarvis move the mouse.")
    time.sleep(_ARRIVES_S)


def _send(flags: int, data: int = 0) -> None:
    event = _Input(_MOUSE, _MouseInput(data=data, flags=flags))
    if _user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(event)) != 1:
        raise PcError("Windows did not take the click.")
