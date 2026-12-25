from __future__ import annotations

import pytest

from jarvis.names import find

NAMES = [
    "Discord",
    "File Explorer",
    "Google Chrome",
    "Google Chrome Dev",
    "Google Drive",
    "LM Studio",
    "OneNote",
    "Office Language Preferences",
    "VLC media player",
    "VLC media player - reset preferences and cache files",
    "Visual Studio Code",
    "Visual Studio Installer",
    "WebStorm",
]


@pytest.mark.parametrize(
    ("said", "meant"),
    [
        ("chrome", "Google Chrome"),
        ("google chrome dev", "Google Chrome Dev"),
        ("Explorer", "File Explorer"),
        ("web storm", "WebStorm"),
        ("one note", "OneNote"),
        ("VS Code", "Visual Studio Code"),
        ("vlc media player", "VLC media player"),
    ],
)
def test_finds_what_was_said(said: str, meant: str) -> None:
    assert find(said, ((n, n) for n in NAMES)).item == meant


@pytest.mark.parametrize(
    ("said", "choices"),
    [
        ("visual studio", {"Visual Studio Code", "Visual Studio Installer"}),
        ("google", {"Google Chrome", "Google Drive", "Google Chrome Dev"}),
        ("vlc", {"VLC media player", "VLC media player - reset preferences and cache files"}),
        ("office", {"Office Language Preferences"}),  # not what is meant by it
        ("web strom", {"WebStorm"}),
        ("whatsapp", set[str]()),
        ("vs coat", set[str]()),
        ("...", set[str]()),
    ],
)
def test_does_not_guess(said: str, choices: set[str]) -> None:
    found = find(said, ((n, n) for n in NAMES))
    assert found.item is None
    assert set(found.choices) == choices


def test_one_thing_can_have_two_names() -> None:
    named = [("Windows Terminal Host", 1), ("WindowsTerminal", 1), ("Notepad", 2)]
    assert find("terminal", named, spare_words=2).item == 1
    assert find("windows terminal", named).item == 1


def test_a_name_written_exactly_so_comes_first() -> None:
    named = [("Notepad++", 1), ("Notepad", 2)]
    assert find("notepad", named).item == 2
    assert find("Notepad++", reversed(named)).item == 1


def test_signs_that_are_said_are_meant() -> None:
    assert find("Notepad++", [("Notepad", 1)]).item is None
    assert find("Notepad++", [("Notepad", 1)]).choices == ("Notepad",)
    assert find("notepad ++", [("Notepad", 1), ("Notepad++", 2)]).item == 2
    assert find("Notepad", [("Notepad++", 2), ("Notepad", 1)]).item == 1
