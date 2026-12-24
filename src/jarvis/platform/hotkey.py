"""A global hotkey on its own Win32 message thread.

Adapted from snipline (github.com/Surge77/snipline, src/snipline/platform/hotkey.py @ 719de88,
MIT), which hosts it on Qt's event loop instead (ADR-0008). `RegisterHotKey` is used rather than a
keyboard hook because it receives exactly one combination and nothing else the user types.
"""

from __future__ import annotations

import ctypes
import threading
from collections.abc import Callable, Generator
from contextlib import contextmanager
from ctypes import wintypes

from jarvis.platform.keys import HotkeySpec

WM_QUIT = 0x0012
WM_HOTKEY = 0x0312
ERROR_HOTKEY_ALREADY_REGISTERED = 1409
_HOTKEY_ID = 1

# use_last_error: without it, GetLastError() is whatever unrelated call ran last.
_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_user32.RegisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT)
_user32.GetMessageW.argtypes = (wintypes.LPMSG, wintypes.HWND, wintypes.UINT, wintypes.UINT)
_user32.PostThreadMessageW.argtypes = (
    wintypes.DWORD,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
)


class HotkeyError(RuntimeError):
    """Registration failed. The message is fit to show the user."""


class Hotkey:
    """Calls `on_press` on its own thread each time the combination is pressed."""

    def __init__(self, spec: HotkeySpec, on_press: Callable[[], None], option: str) -> None:
        self._spec = spec
        self._on_press = on_press
        self._option = option  # the command line option that chooses another
        self._thread = threading.Thread(target=self._run, name="hotkey", daemon=True)
        self._ready = threading.Event()
        self._error: int | None = None
        self.thread_id = 0

    def start(self) -> None:
        """Claim the combination. Raises HotkeyError if Windows refuses."""
        self._thread.start()
        self._ready.wait()
        if self._error is not None:
            raise HotkeyError(self._explain(self._error))

    def stop(self) -> None:
        if self._thread.is_alive():
            _user32.PostThreadMessageW(self.thread_id, WM_QUIT, 0, 0)
            self._thread.join(timeout=2)

    def _explain(self, code: int) -> str:
        if code == ERROR_HOTKEY_ALREADY_REGISTERED:
            taken = f"{self._spec} is already taken by another program."
            return f"{taken} Choose another with {self._option}."
        return f"Windows refused to register {self._spec} (error {code})."

    def _run(self) -> None:
        # Registered against this thread, so WM_HOTKEY arrives in its message queue.
        self.thread_id = _kernel32.GetCurrentThreadId()
        if not _user32.RegisterHotKey(None, _HOTKEY_ID, self._spec.modifiers, self._spec.vk):
            self._error = ctypes.get_last_error()
            self._ready.set()
            return
        self._ready.set()
        try:
            message = wintypes.MSG()
            while _user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:  # 0: WM_QUIT
                if message.message == WM_HOTKEY:
                    self._on_press()
        finally:
            _user32.UnregisterHotKey(None, _HOTKEY_ID)


@contextmanager
def held(*hotkeys: Hotkey, if_free: Hotkey | None = None) -> Generator[HotkeyError | None]:
    """All of them, or HotkeyError and none. Gives the reason if the one `if_free` is missing."""
    missing: HotkeyError | None = None
    started: list[Hotkey] = []
    try:
        for hotkey in hotkeys:
            hotkey.start()
            started.append(hotkey)
        if if_free is not None:
            try:
                if_free.start()
                started.append(if_free)
            except HotkeyError as exc:
                missing = exc
        yield missing
    finally:
        for hotkey in started:
            hotkey.stop()
