"""A message for a user who has no terminal to read it in."""

from __future__ import annotations

import ctypes
from ctypes import wintypes

_ICON_INFORMATION, _TO_FRONT = 0x40, 0x10000

_user32 = ctypes.WinDLL("user32")
_user32.MessageBoxW.argtypes = (wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT)


def tell(text: str) -> None:
    """Returns when they have closed it."""
    _user32.MessageBoxW(None, text, "Jarvis", _ICON_INFORMATION | _TO_FRONT)
