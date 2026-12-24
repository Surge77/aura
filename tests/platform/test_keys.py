"""A hotkey must register exactly what was typed, or say why not."""

import pytest

from jarvis.platform.keys import (
    MOD_ALT,
    MOD_CONTROL,
    MOD_NOREPEAT,
    MOD_SHIFT,
    MOD_WIN,
    parse_hotkey,
)


@pytest.mark.parametrize(
    ("text", "modifiers", "vk", "shown"),
    [
        ("Ctrl+Alt+A", MOD_CONTROL | MOD_ALT, ord("A"), "Ctrl+Alt+A"),
        (" control + shift + space ", MOD_CONTROL | MOD_SHIFT, 0x20, "Ctrl+Shift+Space"),
        ("win+f12", MOD_WIN, 0x7B, "F12"),
        ("ALT+9", MOD_ALT, ord("9"), "Alt+9"),
    ],
)
def test_parses_and_shows(text: str, modifiers: int, vk: int, shown: str) -> None:
    spec = parse_hotkey(text)

    assert (spec.modifiers, spec.vk) == (modifiers | MOD_NOREPEAT, vk)
    assert str(spec).endswith(shown)
    assert parse_hotkey(str(spec)) == spec


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("", "needs at least one"),
        ("a", "needs at least one"),
        ("f5", "needs at least one"),
        ("a+ctrl", "not a modifier"),
        ("ctrl+", "not a key"),
        ("ctrl+ctrl+a", "twice"),
        ("ctrl+f13", "not a key"),
        ("ctrl+alt", "not a key"),
        ("ctrl+é", "not a key"),
        ("ctrl+²", "not a key"),
        ("ctrl+f²", "not a key"),
    ],
)
def test_refuses_with_a_reason(text: str, reason: str) -> None:
    with pytest.raises(ValueError, match=reason):
        parse_hotkey(text)
