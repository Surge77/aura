"""Putting files and folders into the Recycle Bin, as the Delete key does."""

from __future__ import annotations

import ctypes
from collections.abc import Sequence
from ctypes import wintypes
from pathlib import Path

from jarvis.pc import PcError

_DELETE = 3
# With undo; without a question, a progress window or an error window. If something does not fit
# into the bin, Windows itself asks before it is gone for good.
_FLAGS = 0x0040 | 0x0010 | 0x0004 | 0x0400 | 0x4000
_FIXED = 3  # a USB stick has no Recycle Bin


class _Operation(ctypes.Structure):
    _fields_ = (
        ("window", wintypes.HWND),
        ("what", wintypes.UINT),
        ("paths", ctypes.c_void_p),
        ("to", ctypes.c_void_p),
        ("flags", ctypes.c_uint16),
        ("aborted", wintypes.BOOL),
        ("names", ctypes.c_void_p),
        ("title", wintypes.LPCWSTR),
    )


_shell32 = ctypes.WinDLL("shell32")
_shell32.SHFileOperationW.argtypes = (ctypes.POINTER(_Operation),)
_kernel32 = ctypes.WinDLL("kernel32")
_kernel32.GetDriveTypeW.argtypes = (wintypes.LPCWSTR,)


def recycle(paths: Sequence[Path]) -> None:
    for path in paths:
        if _kernel32.GetDriveTypeW(path.anchor) != _FIXED:
            raise PcError(f"{path.anchor} has no Recycle Bin, so nothing was deleted.")
    listed = ctypes.create_unicode_buffer("\0".join(str(path) for path in paths) + "\0")
    operation = _Operation(what=_DELETE, paths=ctypes.cast(listed, ctypes.c_void_p), flags=_FLAGS)
    failed = _shell32.SHFileOperationW(ctypes.byref(operation))
    if failed or operation.aborted:
        raise PcError("Windows did not delete all of it: something may be open in a program.")
