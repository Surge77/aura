"""Pressing keys for the user: a few fixed shortcuts, and text as text.

The model names a key only if the user has taken the limits off (ADR-0050): it could be the approval
key (ADR-0027). Text is sent as characters,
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
_EXTENDED = 0x1
_NAMED = {
    **{"ctrl": _CONTROL, "control": _CONTROL, "shift": _SHIFT, "alt": _ALT, "win": _LEFT_WIN},
    **{"windows": _LEFT_WIN, "enter": _ENTER, "return": _ENTER, "tab": 0x09, "esc": 0x1B},
    **{"escape": 0x1B, "space": 0x20, "backspace": 0x08, "delete": 0x2E, "del": 0x2E},
    **{"insert": 0x2D, "home": 0x24, "end": 0x23, "pageup": _PAGE_UP, "pagedown": _PAGE_DOWN},
    **{"left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "menu": 0x5D, "printscreen": 0x2C},
    **{"plus": 0xBB, "minus": 0xBD, "comma": 0xBC, "period": 0xBE},
    **{f"f{n}": 0x6F + n for n in range(1, 25)},
    **{character: ord(character.upper()) for character in "abcdefghijklmnopqrstuvwxyz0123456789"},
}
_HELD = (_CONTROL, _SHIFT, _ALT, _LEFT_WIN)  # while another key is pressed
# Without a mark, these are those of the number pad.
_FAR_AWAY = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2C, 0x2D, 0x2E, _LEFT_WIN, 0x5D}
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


def press_keys(keys: str, times: int = 1) -> None:
    """Such as "ctrl+shift+t" or "down". ValueError if there are no such keys."""
    names = keys.casefold().replace(" ", "").split("+")
    if unknown := [name for name in names if name not in _NAMED]:
        raise ValueError(f"there is no key {unknown[0]!r}")
    codes = [_NAMED[name] for name in names]
    if any(code not in _HELD for code in codes[:-1]):
        raise ValueError("only ctrl, shift, alt and win can be held with another key")
    _wait_for_free_hands()
    for _ in range(times):
        down = [_key(code, up=False) for code in codes]
        _send([*down, *(_key(code, up=True) for code in reversed(codes))])
        time.sleep(_BETWEEN_S)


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
