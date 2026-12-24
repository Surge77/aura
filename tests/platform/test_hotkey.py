"""The hotkey thread against the real Win32 API, with an unlikely combination."""

from __future__ import annotations

import ctypes
import threading

import pytest

from jarvis.platform.hotkey import WM_HOTKEY, Hotkey, HotkeyError, held
from jarvis.platform.keys import parse_hotkey

SPEC = parse_hotkey("Ctrl+Alt+Shift+F11")


def test_a_press_calls_back_on_the_hotkey_thread() -> None:
    pressed = threading.Event()
    caller: list[str] = []

    def on_press() -> None:
        caller.append(threading.current_thread().name)
        pressed.set()

    hotkey = Hotkey(SPEC, on_press, "--key")
    hotkey.start()
    try:
        ctypes.windll.user32.PostThreadMessageW(hotkey.thread_id, WM_HOTKEY, 1, 0)
        assert pressed.wait(timeout=2)
    finally:
        hotkey.stop()

    assert caller == ["hotkey"]


def test_a_taken_combination_is_explained_and_freed_by_stop() -> None:
    first = Hotkey(SPEC, lambda: None, "--key")
    first.start()
    try:
        with pytest.raises(HotkeyError, match=r"taken by another program.*with --deny-key"):
            Hotkey(SPEC, lambda: None, "--deny-key").start()
    finally:
        first.stop()

    again = Hotkey(SPEC, lambda: None, "--key")
    again.start()
    again.stop()


def test_several_are_held_together_or_not_at_all() -> None:
    other = parse_hotkey("Ctrl+Alt+Shift+F12")
    both = (Hotkey(SPEC, lambda: None, "--key"), Hotkey(other, lambda: None, "--deny-key"))
    with held(*both), pytest.raises(HotkeyError):
        Hotkey(other, lambda: None, "--key").start()

    clash = (Hotkey(SPEC, lambda: None, "--key"), Hotkey(SPEC, lambda: None, "--approve-key"))
    with pytest.raises(HotkeyError, match="--approve-key"), held(*clash):
        raise AssertionError("must not get here")
    with held(Hotkey(SPEC, lambda: None, "--key")):  # and the first one is free again
        pass


def test_stopping_twice_is_fine() -> None:
    hotkey = Hotkey(SPEC, lambda: None, "--key")
    hotkey.start()
    hotkey.stop()
    hotkey.stop()


def test_one_that_is_only_wanted_if_free_does_not_stop_the_others() -> None:
    other = parse_hotkey("Ctrl+Alt+Shift+F12")
    look = Hotkey(SPEC, lambda: None, "--look-key")
    with held(Hotkey(SPEC, lambda: None, "--key"), if_free=look) as missing:
        assert "--look-key" in str(missing)
    with held(Hotkey(SPEC, lambda: None, "--key"), if_free=Hotkey(other, print, "-")) as missing:
        assert missing is None
        with pytest.raises(HotkeyError):
            Hotkey(other, lambda: None, "--key").start()
