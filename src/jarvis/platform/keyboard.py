"""Pressing keys for the user: a few fixed shortcuts, and text as text.

The model never names a key: that could be the approval key (ADR-0027). Text is sent as characters,
which Windows does not match against anybody's shortcuts, and only while no key is held down that
would turn a character into one.
"""

from __future__ import annotations

import ctypes
import time
from collections.abc import Iterable, Sequence
from ctypes import wintypes

from jarvis.pc import PcError, Shortcut

_KEYBOARD = 1
_KEY_UP, _CHARACTER = 0x2, 0x4
_CONTROL, _SHIFT, _ALT, _LEFT_WIN, _RIGHT_WIN = 0x11, 0x10, 0x12, 0x5B, 0x5C
_ENTER, _PAGE_UP, _PAGE_DOWN = 0x0D, 0x21, 0x22
_KEYS: dict[Shortcut, tuple[int, ...]] = {
    Shortcut.NEW_TAB: (_CONTROL, ord("T")),
    Shortcut.CLOSE_TAB: (_CONTROL, ord("W")),
    Shortcut.REOPEN_TAB: (_CONTROL, _SHIFT, ord("T")),
    Shortcut.NEXT_TAB: (_CONTROL, _PAGE_DOWN),
    Shortcut.PREVIOUS_TAB: (_CONTROL, _PAGE_UP),
}
_FAR_AWAY = {_PAGE_UP, _PAGE_DOWN}  # without this mark they are those of the number pad
_EXTENDED = 0x1
_RELEASE_S = 3.0  # the user may still hold the approval key
_AT_ONCE = 40  # characters: a program that gets thousands of keys at a time loses some
_BETWEEN_S = 0.01


class _KeyboardInput(ctypes.Structure):
    _fields_ = (
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    )


class _Input(ctypes.Structure):
    _fields_ = (
        ("type", wintypes.DWORD),
        ("ki", _KeyboardInput),
        ("rest", ctypes.c_ubyte * 8),  # the union also holds a mouse event, which is longer
    )


_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.SendInput.argtypes = (wintypes.UINT, ctypes.c_void_p, ctypes.c_int)
_user32.SendInput.restype = wintypes.UINT
_user32.GetAsyncKeyState.argtypes = (ctypes.c_int,)
_user32.GetAsyncKeyState.restype = ctypes.c_short


def press(shortcut: Shortcut) -> None:
    _wait_for_free_hands()
    keys = _KEYS[shortcut]
    down = [_key(vk, up=False) for vk in keys]
    _send([*down, *(_key(vk, up=True) for vk in reversed(keys))])


def write(text: str, *, enter: bool) -> None:
    """A line break is Shift+Enter: in a chat, Enter alone would send the first line."""
    _wait_for_free_hands()
    for start in range(0, len(text), _AT_ONCE):
        events: list[_Input] = []
        for character in text[start : start + _AT_ONCE]:
            events += _line_break() if character == "\n" else _character(character)
        _send(events)
        time.sleep(_BETWEEN_S)
    if enter:
        _send([_key(_ENTER, up=False), _key(_ENTER, up=True)])


def _line_break() -> list[_Input]:
    keys = (_SHIFT, _ENTER)
    return [*(_key(vk, up=False) for vk in keys), *(_key(vk, up=True) for vk in reversed(keys))]


def _character(character: str) -> list[_Input]:
    data = character.encode("utf-16-le")  # two of them for an emoji
    units = [int.from_bytes(data[n : n + 2], "little") for n in range(0, len(data), 2)]
    return [
        _Input(_KEYBOARD, _KeyboardInput(wScan=unit, dwFlags=_CHARACTER | flag))
        for unit in units
        for flag in (0, _KEY_UP)
    ]


def _key(vk: int, *, up: bool) -> _Input:
    flags = (_KEY_UP if up else 0) | (_EXTENDED if vk in _FAR_AWAY else 0)
    return _Input(_KEYBOARD, _KeyboardInput(wVk=vk, dwFlags=flags))


def _send(events: Sequence[_Input]) -> None:
    sent = _user32.SendInput(len(events), (_Input * len(events))(*events), ctypes.sizeof(_Input))
    if sent != len(events):  # another program has blocked the keyboard
        raise PcError("Windows did not take the keys.")


def _wait_for_free_hands() -> None:
    end = time.monotonic() + _RELEASE_S
    while _held((_CONTROL, _SHIFT, _ALT, _LEFT_WIN, _RIGHT_WIN)):
        if time.monotonic() > end:
            raise PcError("Ctrl, Alt, Shift or the Windows key is held down.")
        time.sleep(0.02)


def _held(keys: Iterable[int]) -> bool:
    return any(_user32.GetAsyncKeyState(vk) < 0 for vk in keys)
