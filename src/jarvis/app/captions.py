"""The panel with what is being said, and whether Jarvis hears it. The mouse goes through it."""

from __future__ import annotations

import math
from collections import deque

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFontMetrics, QPainter

from jarvis.app.look import Look
from jarvis.app.panel import Panel, font, lines_of
from jarvis.app.view import View
from jarvis.session.ports import State

WIDTH = 560
_PADDING = 16
_GAP = 8
_LINES = 3  # of Jarvis's words: the last ones
_METER = 44
_BARS = 9
_QUIET_DB, _LOUD_DB = 30.0, 66.0  # of a room, and of somebody talking to the microphone
_SAYS = {
    State.LISTENING: "Listening",
    State.THINKING: "Thinking",
    State.SPEAKING: "",
    State.IDLE: "",
}


class Captions(Panel):
    def __init__(self, look: Look, *, in_pictures: bool = False) -> None:
        super().__init__(look, clicks=False, in_pictures=in_pictures)
        self.setWindowTitle("Jarvis")
        self._small, self._large = font(9.5), font(11)
        self._levels = deque([0.0] * _BARS, maxlen=_BARS)
        self._state = State.IDLE
        self._turn = 0.0  # of the dots
        self.above = ""
        self.lines: list[str] = []
        self.notice: list[str] = []

    @property
    def empty(self) -> bool:
        return not (self.above or self.lines or self.notice)

    def show_view(self, view: View, now: float) -> bool:
        """Whether its size has changed."""
        width = WIDTH - 2 * _PADDING
        self._state = view.state
        said = view.user.strip() or _SAYS[view.state]
        # One line, and its end: that is what the user has just said.
        self.above = QFontMetrics(self._small).elidedText(
            said, Qt.TextElideMode.ElideLeft, width - _METER - 12
        )
        self.lines = lines_of(view.heard(now), self._large, width)[-_LINES:]
        self.notice = lines_of(view.notice, self._small, width)[:_LINES] if view.notice else []
        if self.notice and not said:  # nothing else to say in the first line
            self.notice = lines_of(view.notice, self._small, width - _METER - 12)[:_LINES]
            self.above = self.notice.pop(0)
        height = 2 * _PADDING + self._row(self._small)
        height += _GAP + len(self.lines) * self._row(self._large) if any(self.lines) else 0
        height += _GAP + len(self.notice) * self._row(self._small) if self.notice else 0
        changed = height != self.height() or self.width() != WIDTH
        if changed:
            self.setFixedSize(WIDTH, height)
        self.update()
        return changed

    def tick(self, level_db: float, seconds: float) -> None:
        loud = (level_db - _QUIET_DB) / (_LOUD_DB - _QUIET_DB)
        self._levels.append(min(1.0, max(0.0, loud)))
        self._turn += seconds
        self.update()

    def draw(self, painter: QPainter) -> None:
        small, large = self._row(self._small), self._row(self._large)
        top, width = _PADDING, self.width() - 2 * _PADDING
        self._draw_meter(painter, QRectF(_PADDING, top, _METER, small))
        self._text(painter, self.above, _PADDING + _METER + 12, top, self.look.quiet)
        top += small + _GAP
        painter.setFont(self._large)
        painter.setPen(QColor(self.look.text))
        for line in self.lines if any(self.lines) else []:
            painter.drawText(_PADDING, top, width, large, Qt.AlignmentFlag.AlignVCenter, line)
            top += large
        top += _GAP if any(self.lines) else 0
        for line in self.notice:
            self._text(painter, line, _PADDING, top, self.look.quiet)
            top += small

    def _text(self, painter: QPainter, line: str, left: int, top: int, color: str) -> None:
        painter.setFont(self._small)
        painter.setPen(QColor(color))
        height = self._row(self._small)
        painter.drawText(left, top, WIDTH, height, Qt.AlignmentFlag.AlignVCenter, line)

    def _draw_meter(self, painter: QPainter, area: QRectF) -> None:
        """Bars for a voice, as loud as it is; three dots while there is only waiting."""
        painter.setPen(Qt.PenStyle.NoPen)
        ours = self._state is State.SPEAKING
        painter.setBrush(QColor(self.look.accent if ours else self.look.text))
        if self._state is State.THINKING:
            for dot in range(3):
                wave = 0.5 + 0.5 * math.sin(2 * math.pi * (self._turn - dot * 0.18))
                painter.setOpacity(0.3 + 0.7 * wave)
                painter.drawEllipse(QRectF(area.left() + dot * 11, area.center().y() - 3, 6, 6))
            painter.setOpacity(1.0)
            return
        for bar, level in enumerate(self._levels):
            height = 3 + (area.height() - 3) * (level if self._state is not State.IDLE else 0)
            left = area.left() + bar * (_METER / _BARS)
            painter.drawRoundedRect(
                QRectF(left, area.center().y() - height / 2, 3, height), 1.5, 1.5
            )

    def _row(self, of: object) -> int:
        return QFontMetrics(self._small if of is self._small else self._large).lineSpacing()
