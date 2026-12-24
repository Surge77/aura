"""The icon in the tray: that AURA is running, what it is doing, and the way to end it."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from aura.app.look import Look
from aura.session.ports import State

_SIZE = 64
_SAYS = {
    State.IDLE: "AURA: not listening",
    State.LISTENING: "AURA: listening",
    State.THINKING: "AURA: thinking",
    State.SPEAKING: "AURA: speaking",
}


class Tray(QSystemTrayIcon):
    def __init__(
        self, look: Look, talk: Callable[[], None], end: Callable[[], None], talk_key: str
    ) -> None:
        super().__init__()
        self._icons = {state: _icon(look, state) for state in State}
        self.menu = QMenu()
        self.menu.addAction(f"Talk   {talk_key}").triggered.connect(talk)
        self.menu.addSeparator()
        self.menu.addAction("Quit AURA").triggered.connect(end)
        self.setContextMenu(self.menu)
        self.show_state(State.IDLE)

    def show_state(self, state: State) -> None:
        self.setIcon(self._icons[state])
        self.setToolTip(_SAYS[state])


def _icon(look: Look, state: State) -> QIcon:
    """A ring, filled while the microphone is open: that has to be plain at a glance."""
    picture = QPixmap(_SIZE, _SIZE)
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    color = QColor(look.text if state is State.IDLE else look.accent)
    painter.setPen(QPen(color, 7))
    painter.drawEllipse(QRectF(8, 8, 48, 48))
    if state is not State.IDLE:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(QRectF(20, 20, 24, 24))
    painter.end()
    return QIcon(picture)
