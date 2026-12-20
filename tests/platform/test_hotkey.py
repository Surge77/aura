"""The hotkey thread against the real Win32 API, with an unlikely combination."""

from __future__ import annotations

import ctypes
import threading

import pytest

from aura.platform.hotkey import WM_HOTKEY, Hotkey, HotkeyError
from aura.platform.keys import parse_hotkey

SPEC = parse_hotkey("Ctrl+Alt+Shift+F11")


def test_a_press_calls_back_on_the_hotkey_thread() -> None:
    pressed = threading.Event()
    caller: list[str] = []

    def on_press() -> None:
        caller.append(threading.current_thread().name)
        pressed.set()

    hotkey = Hotkey(SPEC, on_press)
    hotkey.start()
    try:
        ctypes.windll.user32.PostThreadMessageW(hotkey.thread_id, WM_HOTKEY, 1, 0)
        assert pressed.wait(timeout=2)
    finally:
        hotkey.stop()

    assert caller == ["hotkey"]


def test_a_taken_combination_is_explained_and_freed_by_stop() -> None:
    first = Hotkey(SPEC, lambda: None)
    first.start()
    try:
        with pytest.raises(HotkeyError, match="already taken by another program"):
            Hotkey(SPEC, lambda: None).start()
    finally:
        first.stop()

    again = Hotkey(SPEC, lambda: None)
    again.start()
    again.stop()


def test_stopping_twice_is_fine() -> None:
    hotkey = Hotkey(SPEC, lambda: None)
    hotkey.start()
    hotkey.stop()
    hotkey.stop()
