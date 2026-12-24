"""What is on the screen, when, and where."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import replace

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QRect, Qt

from jarvis.app.hud import LINGER_S, Hud
from jarvis.app.look import DARK
from jarvis.app.panel import font, lines_of
from jarvis.app.tray import Tray
from jarvis.app.view import Asked, Controls, Said, View
from jarvis.session.ports import State


class Display:
    def __init__(self) -> None:
        self.now = 100.0
        self.decided: list[tuple[int, bool]] = []
        self.hud = Hud(DARK, clock=lambda: self.now)
        self.controls = Controls(
            talk=lambda: None,
            decide=lambda number, yes: self.decided.append((number, yes)),
            quit=lambda: None,
            level_db=lambda: 50.0,
            talk_key="Ctrl+Alt+A",
            approve_key="Ctrl+Alt+Y",
            deny_key="Ctrl+Alt+N",
        )
        self.hud.ready(self.controls)


@pytest.fixture
def display(qt: object) -> Iterator[Display]:
    made = Display()
    yield made
    made.hud.close()


def test_nothing_is_shown_until_something_happens_and_not_for_ever(display: Display) -> None:
    hud = display.hud
    assert not hud.captions.isVisible()
    hud.show_view(View(State.LISTENING))
    assert hud.captions.isVisible()
    assert hud.captions.above == "Listening"
    display.now += 60
    hud.tick()
    assert hud.captions.isVisible()  # the microphone is open: that must stay plain to see
    hud.show_view(View(State.IDLE, jarvis=(Said("Done.", 0),)))
    display.now += LINGER_S - 1
    hud.tick()
    assert hud.captions.isVisible()
    display.now += 2
    hud.tick()
    assert not hud.captions.isVisible()


def test_words_come_with_the_voice(display: Display) -> None:
    said = (Said("One.", 0), Said(" Two.", 105))
    display.hud.show_view(View(State.SPEAKING, jarvis=said))
    assert display.hud.captions.lines == ["One."]
    display.now = 106
    display.hud.tick()
    assert display.hud.captions.lines == ["One. Two."]


def test_the_card_stays_in_place_while_the_words_above_it_grow(display: Display) -> None:
    hud, asked = display.hud, Asked(1, ("Open x",), False, 160)
    hud.show_view(View(State.SPEAKING, asked=asked))
    before = hud.card.geometry()
    hud.show_view(View(State.SPEAKING, jarvis=(Said("word " * 60, 0),), asked=asked))
    assert hud.card.geometry() == before
    assert not hud.card.geometry().intersects(hud.captions.geometry())
    assert QRect(hud.card.screen().availableGeometry()).contains(hud.captions.geometry())


def test_it_comes_back_when_its_monitor_is_gone(display: Display) -> None:
    hud = display.hud
    hud.show_view(View(State.SPEAKING, asked=Asked(1, ("Open x",), False, 160)))
    before = hud.card.geometry()
    hud._screen = QRect(5000, 0, 1920, 1080)  # pyright: ignore[reportPrivateUsage]
    hud.card.move(5600, 900)
    hud.show_view(View(State.SPEAKING, user="Hello", asked=hud.view.asked))
    assert hud.card.geometry() == before


def test_an_open_request_does_not_go_away_by_itself(display: Display) -> None:
    display.hud.show_view(View(State.IDLE, asked=Asked(7, ("Open x",), False, 160)))
    display.now += LINGER_S + 5
    display.hud.tick()
    assert display.hud.card.isVisible()
    display.hud.card.refuse.click()
    assert display.decided == [(7, False)]
    display.hud.show_view(View(State.IDLE, notice="Refused."))
    assert not display.hud.card.isVisible()


def test_the_tray_says_whether_the_microphone_is_open(qt: object) -> None:
    def said(*, by_voice: bool) -> list[str]:
        tray = Tray(DARK, lambda: None, lambda: None, "Ctrl+Alt+A", by_voice=lambda: by_voice)
        tips = [tray.toolTip()]
        for state in (State.LISTENING, State.IDLE):
            tray.show_state(state)
            tips.append(tray.toolTip())
        return tips

    off, waiting = "Jarvis: not listening", 'Jarvis: waiting for "hey Jarvis"'
    assert said(by_voice=False) == [off, "Jarvis: listening", off]
    assert said(by_voice=True) == [waiting, "Jarvis: listening", waiting]


def test_the_tray_notices_when_the_microphone_is_gone(display: Display) -> None:
    there = [True]
    display.hud.ready(replace(display.controls, by_voice=lambda: there[0]))
    assert display.hud.tray is not None
    assert "waiting" in display.hud.tray.toolTip()
    there[0] = False
    display.hud.show_view(View(State.IDLE, notice="The audio device went away."))
    assert display.hud.tray.toolTip() == "Jarvis: not listening"


def test_the_mouse_goes_through_the_words(display: Display) -> None:
    flags = display.hud.captions.windowFlags()
    assert flags & Qt.WindowType.WindowTransparentForInput
    assert flags & Qt.WindowType.WindowDoesNotAcceptFocus


@pytest.mark.parametrize("text", ["", "one", "a word " * 40, "x" * 400, "🙂 名前 é " * 40])
def test_breaking_lines_loses_nothing(qt: object, text: str) -> None:
    lines = lines_of(text, font(11), 300)
    assert "".join("".join(lines).split()) == "".join(text.split())


_REAL = """
import ctypes, sys
from PySide6.QtWidgets import QApplication
from jarvis.app.captions import Captions
from jarvis.app.card import RequestCard
from jarvis.app.look import DARK
app = QApplication([])
get = ctypes.windll.user32.GetWindowLongW
for window in (Captions(DARK), RequestCard(DARK, print)):
    affinity = ctypes.c_uint()
    handle = int(window.winId())
    ctypes.windll.user32.GetWindowDisplayAffinity(ctypes.c_void_p(handle), ctypes.byref(affinity))
    print(get(ctypes.c_void_p(handle), -20) & 0xFFFFFFFF, affinity.value)
"""


def test_windows_is_told_the_same() -> None:
    """With real windows, which are never shown."""
    env = {**os.environ, "QT_QPA_PLATFORM": "windows"}
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-c", _REAL], env=env, capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 0, done.stderr
    captions, card = (tuple(map(int, line.split())) for line in done.stdout.splitlines())
    topmost, through, tool, no_focus = 0x8, 0x20, 0x80, 0x08000000
    for style, affinity in (captions, card):
        assert style & topmost
        assert style & tool
        assert style & no_focus
        assert affinity == 0x11  # left out of pictures of the screen
    assert captions[0] & through
    assert not card[0] & through
