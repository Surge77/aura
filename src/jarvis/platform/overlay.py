"""Keeps a window of Jarvis's own out of pictures and recordings of the screen."""

from __future__ import annotations

import ctypes
from ctypes import wintypes

_EXCLUDE_FROM_CAPTURE = 0x11  # Windows 10 of May 2020 or later; what is behind is recorded

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.SetWindowDisplayAffinity.argtypes = (wintypes.HWND, wintypes.DWORD)
_user32.SetWindowDisplayAffinity.restype = wintypes.BOOL


def keep_out_of_pictures(window: int) -> bool:
    """The look key sends a picture of the screen: Jarvis's own words are not what it is about. The
    same goes for a call in which the user shares their screen. False if Windows refuses."""
    return bool(_user32.SetWindowDisplayAffinity(window, _EXCLUDE_FROM_CAPTURE))
