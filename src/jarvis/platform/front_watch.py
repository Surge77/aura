"""What happened to the window in front during a moment, also if it looks the same at its end.

It empties the message queue of its thread, so that has to be one nothing else listens on.
"""

from __future__ import annotations

import ctypes
from collections.abc import Callable, Generator
from contextlib import contextmanager
from ctypes import wintypes
from dataclasses import dataclass

from jarvis.pc import PcError

EVENT_SYSTEM_FOREGROUND = 0x0003
EVENT_OBJECT_NAMECHANGE = 0x800C
_THE_WINDOW = 0  # not a button or a menu in it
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


@dataclass(frozen=True)
class Changes:
    came_to_front: frozenset[int] = frozenset()  # handles of windows
    renamed: frozenset[int] = frozenset()


@contextmanager
def front_changes() -> Generator[Callable[[], Changes]]:
    """Call what it gives to learn the changes so far. Windows queues them for this thread."""
    came: set[int] = set()
    renamed: set[int] = set()

    def heard(_h: int, event: int, window: int | None, part: int, *_: int) -> None:
        if event == EVENT_SYSTEM_FOREGROUND:
            came.add(window or 0)
        elif part == _THE_WINDOW:
            renamed.add(window or 0)

    callback = _Heard(heard)  # has to live as long as the hook
    hooks = [
        _user32.SetWinEventHook(event, event, None, callback, 0, 0, 0)
        for event in (EVENT_SYSTEM_FOREGROUND, EVENT_OBJECT_NAMECHANGE)
    ]

    def so_far() -> Changes:
        message = wintypes.MSG()
        while _user32.PeekMessageW(ctypes.byref(message), None, 0, 0, _PM_REMOVE):
            _user32.DispatchMessageW(ctypes.byref(message))
        return Changes(frozenset(came), frozenset(renamed))

    try:
        if not all(hooks):
            raise PcError("Windows does not say which window is in front.")
        yield so_far
    finally:
        for hook in filter(None, hooks):
            _user32.UnhookWinEvent(hook)
