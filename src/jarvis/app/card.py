"""The card that asks for the user's yes, with two buttons: the same as the two keys (ADR-0005).

A click counts for the request that is on the card, and only once all of it could be read: after a
moment, and after scrolling through it if it is long.
"""

from __future__ import annotations

import time
from collections.abc import Callable

from PySide6.QtCore import QRect, QSize, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFontMetrics,
    QPainter,
    QPaintEvent,
    QSyntaxHighlighter,
    QTextDocument,
    QTextOption,
)
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout

from jarvis.app.look import Look
from jarvis.app.panel import Panel, font, lines_of
from jarvis.app.view import Asked
from jarvis.confirm import SETTLE_S

WIDTH = 560
_PADDING = 16
_AROUND_TEXT = 24
_SCROLL_BAR = 14
_TICK_MS = 100
_IN_ORDER = "\u202d"  # characters from left to right, whatever the script
_CAREFUL = "Careful: Jarvis read a file or your screen first. Did YOU ask for this?"


class _Changes(QSyntaxHighlighter):
    """Lines that go and lines that come, as in any diff."""

    def __init__(self, document: QTextDocument, look: Look) -> None:
        super().__init__(document)
        self._colours = {"-": QColor(look.removed), "+": QColor(look.added)}

    def highlightBlock(self, text: str) -> None:  # noqa: N802 - Qt's name
        if colour := self._colours.get(text.removeprefix(_IN_ORDER)[:1]):
            self.setFormat(0, len(text.encode("utf-16-le")) // 2, colour)


class RequestCard(Panel):
    def __init__(
        self,
        look: Look,
        decide: Callable[[int, bool], None],
        *,
        in_pictures: bool = False,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__(look, clicks=True, in_pictures=in_pictures)
        self.setWindowTitle("Jarvis needs your key")
        self._decide = decide
        self._clock = clock
        self._keys = "", ""
        self.asked: Asked | None = None
        self._total_s = 1.0
        self._seen_at: float | None = None  # when it was first on the screen
        self._shown_to = 0  # rows that have been on the card, from the first on without a gap
        self._read = False  # all of them
        self._pressed: int | None = None  # the request that was there when the mouse went down
        self._title, self._left = QLabel("Jarvis wants to do this:"), QLabel()
        self.careful, self.body = QLabel(_CAREFUL), QPlainTextEdit()
        self.allow, self.refuse = QPushButton(), QPushButton()
        self._lay_out()
        self._colours = _Changes(self.body.document(), look)
        self.allow.clicked.connect(self._allowed)
        self.refuse.clicked.connect(self._refused)
        for button in (self.allow, self.refuse):
            button.pressed.connect(self._press)
        self.body.verticalScrollBar().valueChanged.connect(self._scrolled)
        self._timer = QTimer(self)
        self._timer.setInterval(_TICK_MS)
        self._timer.timeout.connect(self.tick)

    def set_keys(self, approve: str, deny: str) -> None:
        self._keys = approve, deny

    def show_request(self, asked: Asked, highest: int) -> None:
        self.asked, self._seen_at, self._read, self._shown_to = asked, None, False, 0
        self._total_s = max(1.0, asked.until - self._clock())
        self.careful.setVisible(asked.after_reading)
        # Hebrew or Arabic in a command would otherwise change the order of what is around it.
        lines = [line if line.isascii() else _IN_ORDER + line for line in asked.lines]
        self.body.setPlainText("\n".join(lines))
        width = WIDTH - 2 * _PADDING - _AROUND_TEXT - _SCROLL_BAR
        rows = sum(len(lines_of(line, self.body.font(), width)) for line in lines)
        # One row more than there is: a card that asks to scroll a short text is a nuisance.
        needed = (rows + 1) * QFontMetrics(self.body.font()).lineSpacing() + _AROUND_TEXT
        self.body.setFixedHeight(min(needed, max(80, highest - 170)))
        self.refuse.setText(f"Refuse   {self._keys[1]}")
        self._style(careful=asked.after_reading)
        self.setFixedWidth(WIDTH)
        self.adjustSize()
        self.tick()
        self._timer.start()

    def withdraw(self) -> None:
        self.asked = None
        self._timer.stop()
        self.hide()

    @property
    def ready(self) -> bool:
        """Whether a yes would be a yes to what is on the card."""
        if self.asked is None or self._seen_at is None:
            return False
        return self._read and self._clock() - self._seen_at >= SETTLE_S

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt's name
        super().paintEvent(event)
        if self._seen_at is None and self.asked is not None:
            self._seen_at = self._clock()

    def draw(self, painter: QPainter) -> None:
        """The time that is left, as a line along the bottom."""
        if self.asked is None:
            return
        part = max(0.0, (self.asked.until - self._clock()) / self._total_s)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(self.look.quiet))
        width = round((self.width() - 2 * _PADDING) * part)
        painter.drawRect(QRect(_PADDING, self.height() - 6, width, 2))

    def _press(self) -> None:
        self._pressed = self.asked.number if self.asked is not None else None

    def _allowed(self) -> None:
        if self.ready:
            self._clicked(approve=True)

    def _refused(self) -> None:
        self._clicked(approve=False)

    def _clicked(self, *, approve: bool) -> None:
        """Not if the request changed while the button was held down."""
        if self.asked is not None and self.asked.number == self._pressed:
            self._decide(self.asked.number, approve)

    def _scrolled(self) -> None:
        self.tick()

    def tick(self) -> None:
        if self.asked is None:
            return
        bar = self.body.verticalScrollBar()
        if self._seen_at is not None and bar.value() <= self._shown_to:  # nothing skipped
            self._shown_to = max(self._shown_to, bar.value() + bar.pageStep())
            self._read = self._read or bar.value() >= bar.maximum()
        self.allow.setEnabled(self.ready)
        unread = self._seen_at is not None and not self._read
        self.allow.setText("Scroll through it first" if unread else f"Allow   {self._keys[0]}")
        self._left.setText(f"{max(0, round(self.asked.until - self._clock()))} s")
        self.update()

    def _lay_out(self) -> None:
        self._title.setFont(font(11, bold=True))
        self.careful.setFont(font(10, bold=True))
        self._left.setFont(font(9.5))
        self.body.setFont(font(9.5, mono=True))
        self.body.setReadOnly(True)
        self.body.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.body.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.body.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        head, buttons, whole = QHBoxLayout(), QHBoxLayout(), QVBoxLayout(self)
        head.addWidget(self._title)
        head.addStretch()
        head.addWidget(self._left)
        for button in (self.allow, self.refuse):
            button.setFont(font(10))
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setMinimumSize(QSize(0, 34))
            buttons.addWidget(button, 1)
        whole.setContentsMargins(_PADDING, _PADDING, _PADDING, _PADDING)
        whole.setSpacing(10)
        for part in (head, self.careful, self.body, buttons):
            whole.addLayout(part) if isinstance(part, QHBoxLayout) else whole.addWidget(part)

    def _style(self, *, careful: bool) -> None:
        """After reading, neither button is the obvious one."""
        look = self.look
        accent, on_accent = look.accent, look.on_accent
        plain = f"background: {look.button}; color: {look.text}; border: 1px solid {look.border};"
        main = f"background: {accent}; color: {on_accent}; border: 1px solid {accent};"
        self.setStyleSheet(
            f"QLabel {{ color: {look.text}; }}"
            f"QPlainTextEdit {{ background: {look.code}; color: {look.text};"
            f" border: 1px solid {look.border}; border-radius: 4px; padding: 6px; }}"
            f"QPushButton {{ {plain} border-radius: 4px; padding: 0 12px; }}"
            f"QPushButton:hover {{ background: {look.button_hover}; }}"
            f"QPushButton#allow {{ {plain if careful else main} }}"
            f"QPushButton#allow:disabled {{ {plain} color: {look.quiet}; }}"
        )
        self.allow.setObjectName("allow")
        self._left.setStyleSheet(f"color: {look.quiet};")
        self.careful.setStyleSheet(f"color: {look.careful};")
