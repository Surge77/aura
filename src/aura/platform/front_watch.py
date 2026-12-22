"""Which windows came to the front during a moment, also if they are gone again at its end."""

from __future__ import annotations

import ctypes
from collections.abc import Callable, Generator
from contextlib import contextmanager
from ctypes import wintypes

from aura.pc import PcError

EVENT_SYSTEM_FOREGROUND = 0x0003
_PM_REMOVE = 1

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_Heard = ctypes.WINFUNCTYPE(
    None,
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.HWND,
    wintypes.LONG,
    wintypes.LONG,
    wintypes.DWORD,
    wintypes.DWORD,
)
_user32.SetWinEventHook.argtypes = (
    wintypes.UINT,
    wintypes.UINT,
    wintypes.HMODULE,
    _Heard,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.UINT,
)
_user32.SetWinEventHook.restype = wintypes.HANDLE
_user32.UnhookWinEvent.argtypes = (wintypes.HANDLE,)
_user32.PeekMessageW.argtypes = (
    ctypes.POINTER(wintypes.MSG),
    wintypes.HWND,
    wintypes.UINT,
    wintypes.UINT,
    wintypes.UINT,
)
_user32.DispatchMessageW.argtypes = (ctypes.POINTER(wintypes.MSG),)


@contextmanager
def front_changes() -> Generator[Callable[[], list[int]]]:
    """Call what it gives to learn the handles so far. Windows queues them for this thread."""
    seen: list[int] = []

    def heard(_h: int, _e: int, window: int | None, *_: int) -> None:
        seen.append(window or 0)

    callback = _Heard(heard)  # has to live as long as the hook
    hook = _user32.SetWinEventHook(
        EVENT_SYSTEM_FOREGROUND, EVENT_SYSTEM_FOREGROUND, None, callback, 0, 0, 0
    )
    if not hook:
        raise PcError("Windows does not say which window is in front.")

    def so_far() -> list[int]:
        message = wintypes.MSG()
        while _user32.PeekMessageW(ctypes.byref(message), None, 0, 0, _PM_REMOVE):
            _user32.DispatchMessageW(ctypes.byref(message))
        return list(seen)

    try:
        yield so_far
    finally:
        _user32.UnhookWinEvent(hook)
