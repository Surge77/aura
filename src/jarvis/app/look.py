"""Colours and measures of the display: those of Windows 11's own flyouts, light and dark.

The names and values are from Microsoft's Fluent design system. The display sits where Windows
shows the volume, and should look as if it belonged there.
"""

from __future__ import annotations

from dataclasses import dataclass

FONT = ("Segoe UI Variable Text", "Segoe UI")
MONO = ("Cascadia Mono", "Consolas")


@dataclass(frozen=True)
class Look:
    background: str
    border: str
    text: str
    quiet: str  # the user's words, notices
    accent: str
    on_accent: str
    button: str
    button_hover: str
    code: str  # behind what will happen
    careful: str
    added: str
    removed: str
    radius: int = 8


DARK = Look(
    background="#F22C2C2C",
    border="#1FFFFFFF",
    text="#FFFFFFFF",
    quiet="#C8FFFFFF",
    accent="#FF60CDFF",
    on_accent="#FF000000",
    button="#0FFFFFFF",
    button_hover="#1AFFFFFF",
    code="#FF1C1C1C",
    careful="#FFFCE100",
    added="#FF6CCB5F",
    removed="#FFFF99A4",
)
LIGHT = Look(
    background="#F7F9F9F9",
    border="#1F000000",
    text="#E4000000",
    quiet="#9E000000",
    accent="#FF005FB8",
    on_accent="#FFFFFFFF",
    button="#B3FFFFFF",
    button_hover="#FFF0F0F0",
    code="#FFFFFFFF",
    careful="#FF9D5D00",
    added="#FF0F7B0F",
    removed="#FFC42B1C",
)
