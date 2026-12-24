"""A timer is up: a chime, and a notification with what it was for.

The notification reaches the user whatever is in front of the terminal. The chime does not go
through Jarvis's own output, which is only open during a conversation.
"""

from __future__ import annotations

import ctypes
import io
import logging
import threading
import time
import wave
import winsound
from ctypes import wintypes
from functools import cache

import numpy as np

log = logging.getLogger(__name__)

_RATE = 24_000
_NOTES_HZ = (784.0, 1047.0)
_TIMES = 3
_SHOWN_S = 12.0  # the notification goes with its icon

_NIM_ADD, _NIM_DELETE = 0, 2
_NIF_ICON, _NIF_TIP, _NIF_INFO = 0x2, 0x4, 0x10
_NIIF_INFO, _NIIF_NOSOUND = 0x1, 0x10
_IDI_INFORMATION = 32516
_HWND_MESSAGE = -3


class _NotifyIconData(ctypes.Structure):
    _fields_ = (
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256),
        ("uVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
        ("guidItem", ctypes.c_byte * 16),
        ("hBalloonIcon", wintypes.HICON),
    )


_shell32 = ctypes.WinDLL("shell32")
_user32 = ctypes.WinDLL("user32")
_shell32.Shell_NotifyIconW.argtypes = (wintypes.DWORD, ctypes.POINTER(_NotifyIconData))
_user32.LoadIconW.argtypes = (wintypes.HINSTANCE, ctypes.c_void_p)
_user32.LoadIconW.restype = wintypes.HICON
_user32.CreateWindowExW.argtypes = (
    wintypes.DWORD,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.DWORD,
    *(ctypes.c_int,) * 4,
    wintypes.HWND,
    wintypes.HMENU,
    wintypes.HINSTANCE,
    ctypes.c_void_p,
)
_user32.CreateWindowExW.restype = wintypes.HWND
_user32.DestroyWindow.argtypes = (wintypes.HWND,)


def ring(title: str, text: str) -> None:
    """Returns at once. The thread is a daemon: quitting does not wait for it."""
    threading.Thread(target=_ring, args=(title, text), name="alarm", daemon=True).start()


def _ring(title: str, text: str) -> None:
    window = _user32.CreateWindowExW(
        0, "STATIC", "Jarvis", 0, 0, 0, 0, 0, _HWND_MESSAGE, None, None, None
    )
    icon = _NotifyIconData(cbSize=ctypes.sizeof(_NotifyIconData), hWnd=window, uID=1)
    icon.uFlags = _NIF_ICON | _NIF_TIP | _NIF_INFO
    icon.hIcon = _user32.LoadIconW(None, _IDI_INFORMATION)
    icon.szTip, icon.szInfoTitle, icon.szInfo = "Jarvis", title[:63], text[:255]
    icon.dwInfoFlags = _NIIF_INFO | _NIIF_NOSOUND
    started = time.monotonic()
    if not _shell32.Shell_NotifyIconW(_NIM_ADD, ctypes.byref(icon)):
        log.warning("Windows did not show the notification")
    try:
        winsound.PlaySound(chime(), winsound.SND_MEMORY | winsound.SND_NODEFAULT)
    except RuntimeError as exc:  # no speaker: the notification has to do
        log.warning("no chime: %s", exc)
    time.sleep(max(0.0, _SHOWN_S - (time.monotonic() - started)))
    _shell32.Shell_NotifyIconW(_NIM_DELETE, ctypes.byref(icon))
    _user32.DestroyWindow(window)


@cache
def chime() -> bytes:
    """Two soft bell notes, three times, as a WAV file."""
    parts: list[np.ndarray] = []
    for _ in range(_TIMES):
        for hz, seconds in zip(_NOTES_HZ, (0.25, 0.85), strict=True):
            t = np.arange(int(_RATE * seconds)) / _RATE
            tone = np.sin(2 * np.pi * hz * t) + 0.3 * np.sin(4 * np.pi * hz * t)
            parts.append(tone * np.exp(-4 * t) * np.minimum(t / 0.005, 1))
    pcm = (np.concatenate(parts) * 0.35 * 32767).astype("<i2").tobytes()
    file = io.BytesIO()
    with wave.open(file, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(_RATE)
        out.writeframes(pcm)
    return file.getvalue()
