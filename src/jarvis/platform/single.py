"""Only one Jarvis at a time: two would both answer."""

from __future__ import annotations

import ctypes
from collections.abc import Generator
from contextlib import contextmanager
from ctypes import wintypes

NAME = r"Local\jarvis-voice-assistant"  # Local: another user of this PC can have their own
_ERROR_ALREADY_EXISTS = 183

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
_kernel32.CreateMutexW.restype = wintypes.HANDLE
_kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)


@contextmanager
def alone(name: str = NAME) -> Generator[bool]:
    """Whether this is the first one. Windows lets go of the name when the process ends."""
    ctypes.set_last_error(0)
    mark = _kernel32.CreateMutexW(None, False, name)
    # No mark at all: the other one runs as administrator, and Windows lets nobody else near it.
    first = bool(mark) and ctypes.get_last_error() != _ERROR_ALREADY_EXISTS
    try:
        yield first
    finally:
        if mark:
            _kernel32.CloseHandle(mark)
