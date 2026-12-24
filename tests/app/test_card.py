"""The card with the two buttons: a click must mean what the user has read."""

from __future__ import annotations

from collections.abc import Iterator
from typing import cast

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QPushButton

from jarvis.app.card import RequestCard
from jarvis.app.look import DARK
from jarvis.app.view import Asked
from jarvis.confirm import SETTLE_S


class Shown:
    def __init__(self) -> None:
        self.now = 100.0
        self.decided: list[tuple[int, bool]] = []
        self.card = RequestCard(
            DARK, lambda number, yes: self.decided.append((number, yes)), clock=lambda: self.now
        )
        self.card.set_keys("Ctrl+Alt+Y", "Ctrl+Alt+N")

    def ask(
        self, *lines: str, number: int = 1, after_reading: bool = False, highest: int = 600
    ) -> None:
        self.card.show_request(Asked(number, lines, after_reading, self.now + 60), highest)
        self.card.show()
        self.wait(0)

    def wait(self, seconds: float) -> None:
        QApplication.processEvents()
        self.card.grab()  # draws it
        self.now += seconds
        self.card.tick()

    def click(self, button: QPushButton) -> None:
        at = QPointF(button.rect().center())
        for kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
            left, none = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
            event = QMouseEvent(kind, at, button.mapToGlobal(at), left, left, none)
            QApplication.sendEvent(button, event)


@pytest.fixture
def shown(qt: object) -> Iterator[Shown]:
    made = Shown()
    yield made
    made.card.close()


def test_a_yes_counts_once_the_request_could_be_read(shown: Shown) -> None:
    shown.ask("Open in your browser:", "https://example.com/")
    shown.click(shown.card.allow)
    shown.wait(SETTLE_S - 0.1)
    shown.click(shown.card.allow)
    assert shown.decided == []
    shown.wait(0.2)
    shown.click(shown.card.allow)
    assert shown.decided == [(1, True)]


def test_a_no_counts_at_once(shown: Shown) -> None:
    shown.ask("Open in your browser:", "https://example.com/")
    shown.click(shown.card.refuse)
    assert shown.decided == [(1, False)]


def test_the_time_starts_again_with_the_next_request(shown: Shown) -> None:
    shown.ask("Open one")
    shown.wait(5)
    shown.ask("Open another", number=2)
    shown.click(shown.card.allow)
    assert shown.decided == []
    shown.wait(1)
    shown.click(shown.card.allow)
    assert shown.decided == [(2, True)]


def test_a_card_that_nobody_has_seen_is_never_ready(shown: Shown) -> None:
    shown.card.show_request(Asked(1, ("Open",), False, 160.0), 600)
    shown.now += 30
    shown.card.tick()
    assert not shown.card.ready


def test_a_long_request_has_to_be_scrolled_through(shown: Shown) -> None:
    shown.ask("Change a.py:", *(f"+line {n}" for n in range(60)))
    shown.wait(5)
    shown.click(shown.card.allow)
    assert shown.decided == []
    assert "Scroll" in shown.card.allow.text()
    bar = shown.card.body.verticalScrollBar()
    bar.setValue(bar.maximum())  # dragged past the middle
    shown.click(shown.card.allow)
    assert shown.decided == []
    for row in range(0, bar.maximum() + 3, 3):  # with the wheel
        bar.setValue(row)
    assert "Ctrl+Alt+Y" in shown.card.allow.text()
    bar.setValue(0)  # it was read: going back changes nothing
    shown.click(shown.card.allow)
    assert shown.decided == [(1, True)]


@pytest.mark.parametrize("rows", [1, 2, 5, 11, 16])
@pytest.mark.parametrize("line", ["short", "word " * 40, "x" * 300, "名前 🙂 " * 30])
def test_a_request_that_fits_needs_no_scrolling(shown: Shown, rows: int, line: str) -> None:
    shown.ask(*[line.strip()] * rows, highest=4000)
    assert shown.card.body.verticalScrollBar().maximum() == 0
    shown.wait(1)
    assert shown.card.ready


def test_a_button_held_down_while_the_request_changes_decides_nothing(shown: Shown) -> None:
    for number, button in ((1, shown.card.allow), (3, shown.card.refuse)):
        shown.ask("Open one", number=number)
        shown.wait(1)
        button.pressed.emit()
        shown.ask("Delete everything", number=number + 1)
        shown.wait(1)
        button.clicked.emit()
    assert shown.decided == []


def test_other_scripts_do_not_change_the_order_of_a_command(shown: Shown) -> None:
    line = 'copy "\u05d0" "\u0627" C:/out'
    shown.ask(f"+{line}", "plain")
    block = shown.card.body.document().firstBlock()
    drawn = block.layout().lineAt(0)
    text = block.text()
    at = [cast(tuple[float, int], drawn.cursorToX(n))[0] for n in range(1, len(text) + 1)]
    assert text[1:] == f"+{line}"
    assert at == sorted(at)
    assert len(set(at)) == len(at)
    assert block.layout().formats()  # still coloured as a line that comes


def test_nothing_in_a_request_is_markup(shown: Shown) -> None:
    text = "https://example.com/?q=<b>x</b><img src='//server/share/a.png'>"
    shown.ask("Open in your browser:", text)
    assert shown.card.body.toPlainText() == f"Open in your browser:\n{text}"
    assert shown.card.body.isReadOnly()


def test_after_reading_it_says_so_and_yes_is_not_the_obvious_button(shown: Shown) -> None:
    shown.ask("Open", after_reading=True)
    warned = shown.card.careful.isVisible()
    plain = shown.card.styleSheet()
    shown.ask("Open", number=2)
    assert warned
    assert not shown.card.careful.isVisible()
    assert DARK.accent not in plain
    assert DARK.accent in shown.card.styleSheet()


def test_a_withdrawn_request_cannot_be_decided(shown: Shown) -> None:
    shown.ask("Open")
    shown.wait(1)
    shown.card.withdraw()
    shown.click(shown.card.allow)
    shown.click(shown.card.refuse)
    assert shown.decided == []
    assert not shown.card.isVisible()


def test_it_never_takes_the_keyboard(shown: Shown) -> None:
    """What the user types goes on going where it went. Enter must not say yes."""
    flags = shown.card.windowFlags()
    assert flags & Qt.WindowType.WindowDoesNotAcceptFocus
    assert flags & Qt.WindowType.WindowStaysOnTopHint
    assert not flags & Qt.WindowType.WindowTransparentForInput
    assert shown.card.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    for button in (shown.card.allow, shown.card.refuse):
        assert button.focusPolicy() is Qt.FocusPolicy.NoFocus
