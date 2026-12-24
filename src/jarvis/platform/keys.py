"""Hotkey text to a Win32 modifier mask and virtual-key code.

Ported from snipline (github.com/Surge77/snipline, src/snipline/platform/keys.py @ 719de88,
MIT), trimmed to what Jarvis uses (ADR-0008). Parsing is strict: a hotkey that silently registers a
different combination from the one typed looks exactly like a broken tool.
"""

from __future__ import annotations

from dataclasses import dataclass

# Modifier flags for RegisterHotKey, from winuser.h.
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000  # holding the keys down is one press, not many

_MODIFIERS = {
    "ctrl": MOD_CONTROL,
    "control": MOD_CONTROL,
    "alt": MOD_ALT,
    "shift": MOD_SHIFT,
    "win": MOD_WIN,
}
_DISPLAY = ((MOD_CONTROL, "Ctrl"), (MOD_ALT, "Alt"), (MOD_SHIFT, "Shift"), (MOD_WIN, "Win"))
_NAMED_KEYS = {"space": 0x20, "tab": 0x09, "insert": 0x2D, "home": 0x24, "end": 0x23, "pause": 0x13}
_NAMES_BY_KEY = {vk: name.capitalize() for name, vk in _NAMED_KEYS.items()}
_VK_F1 = 0x70
_F_KEYS = 12


@dataclass(frozen=True)
class HotkeySpec:
    modifiers: int
    vk: int

    def __str__(self) -> str:
        names = [name for flag, name in _DISPLAY if self.modifiers & flag]
        if self.vk in _NAMES_BY_KEY:
            names.append(_NAMES_BY_KEY[self.vk])
        elif _VK_F1 <= self.vk < _VK_F1 + _F_KEYS:
            names.append(f"F{self.vk - _VK_F1 + 1}")
        else:
            names.append(chr(self.vk))
        return "+".join(names)


def parse_hotkey(text: str) -> HotkeySpec:
    """Parse "Ctrl+Alt+A". Raises ValueError with a reason fit to show the user."""
    *modifier_names, key_name = (part.strip().lower() for part in text.split("+"))
    modifiers = 0
    for name in modifier_names:
        flag = _MODIFIERS.get(name)
        if flag is None:
            raise ValueError(f"{name!r} in {text!r} is not a modifier (Ctrl, Alt, Shift, Win)")
        if modifiers & flag:
            raise ValueError(f"{name!r} appears twice in {text!r}")
        modifiers |= flag
    if not modifiers:  # a bare key would be taken away from every other program
        raise ValueError(f"{text!r} needs at least one of Ctrl, Alt, Shift or Win")
    return HotkeySpec(modifiers | MOD_NOREPEAT, _key_code(key_name, text))


def _key_code(name: str, text: str) -> int:
    if name in _NAMED_KEYS:
        return _NAMED_KEYS[name]
    if len(name) == 1 and name.isascii() and name.isalnum():
        return ord(name.upper())  # VK codes of letters and digits are their ASCII values
    if name.startswith("f") and name[1:].isdecimal() and 1 <= int(name[1:]) <= _F_KEYS:
        return _VK_F1 + int(name[1:]) - 1
    raise ValueError(f"{name!r} in {text!r} is not a key Jarvis knows")
