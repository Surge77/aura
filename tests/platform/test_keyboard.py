"""What would be sent to Windows. Nothing here presses a key."""

from __future__ import annotations

import sys
from collections.abc import Sequence
from typing import Any

import pytest

from jarvis.pc import PcError, Shortcut

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)

from jarvis.platform import keyboard, rest

SHIFT, CONTROL, ENTER, W = 0x10, 0x11, 0x0D, 0x57
UP, CHARACTER = 0x2, 0x4


def _nothing_held(_: object) -> bool:
    return False


def _ctrl_held(_: object) -> bool:
    return True


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[tuple[int, int, int]]:
    """(key, character, flags) of each event."""
    events: list[tuple[int, int, int]] = []

    def send(batch: Sequence[Any]) -> None:
        events.extend((e.ki.wVk, e.ki.wScan, e.ki.dwFlags) for e in batch)

    monkeypatch.setattr(keyboard, "_send", send)
    monkeypatch.setattr(keyboard, "_held", _nothing_held)
    return events


def test_a_shortcut_lets_go_of_every_key(sent: list[tuple[int, int, int]]) -> None:
    keyboard.press(Shortcut.CLOSE_TAB)
    assert sent == [(CONTROL, 0, 0), (W, 0, 0), (W, 0, UP), (CONTROL, 0, UP)]
    for shortcut in Shortcut:
        sent.clear()
        keyboard.press(shortcut)
        down = [key for key, _, flags in sent if not flags & UP]
        assert down == [key for key, _, flags in reversed(sent) if flags & UP]


def test_text_is_sent_as_characters_and_never_as_keys(sent: list[tuple[int, int, int]]) -> None:
    text = "wW é न 😀" * 20
    keyboard.write(text, enter=False)
    assert all(key == 0 and flags & CHARACTER for key, _, flags in sent)
    units = b"".join(c.to_bytes(2, "little") for _, c, flags in sent if not flags & UP)
    assert units.decode("utf-16-le") == text


def test_enter_alone_is_pressed_only_if_asked(sent: list[tuple[int, int, int]]) -> None:
    keyboard.write("\n", enter=False)
    assert [key for key, _, _ in sent] == [SHIFT, ENTER, ENTER, SHIFT]
    sent.clear()
    keyboard.write("", enter=True)
    assert [key for key, _, _ in sent] == [ENTER, ENTER]


def test_nothing_is_typed_while_the_user_holds_ctrl(
    sent: list[tuple[int, int, int]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(keyboard, "_held", _ctrl_held)
    monkeypatch.setattr(keyboard, "_RELEASE_S", 0.05)
    with pytest.raises(PcError, match="held down"):
        keyboard.write("w", enter=False)
    assert sent == []


def test_a_combination_by_name(sent: list[tuple[int, int, int]]) -> None:
    keyboard.press_keys("Ctrl + w", 2)
    assert sent == [(CONTROL, 0, 0), (W, 0, 0), (W, 0, UP), (CONTROL, 0, UP)] * 2
    sent.clear()
    keyboard.press_keys("win")
    assert len(sent) == 2
    for wrong in ("banana", "a+b", "", "ctrl+"):
        with pytest.raises(ValueError):
            keyboard.press_keys(wrong)
    assert len(sent) == 2


def test_who_runs_the_tests_is_signed_in() -> None:
    assert rest.locked() is False
