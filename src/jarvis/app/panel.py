"""What the windows of the display have in common: a rounded panel that never takes the focus."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPaintEvent, QPen, QTextLayout, QTextOption
from PySide6.QtWidgets import QWidget

from jarvis.app.look import FONT, MONO, Look
from jarvis.platform.overlay import keep_out_of_pictures

_FLAGS = (
    Qt.WindowType.Tool  # not in the taskbar, nor in Alt+Tab
    | Qt.WindowType.FramelessWindowHint
    | Qt.WindowType.WindowStaysOnTopHint
    # What the user types goes on going where it went: a key press in here would mean nothing.
    | Qt.WindowType.WindowDoesNotAcceptFocus
)


class Panel(QWidget):
    def __init__(self, look: Look, *, clicks: bool, in_pictures: bool = False) -> None:
        through = Qt.WindowType(0) if clicks else Qt.WindowType.WindowTransparentForInput
        super().__init__(None, _FLAGS | through)
        self.look = look
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        if not in_pictures:
            keep_out_of_pictures(int(self.winId()))

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt's name
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(self.look.border), 1))
        painter.setBrush(QColor(self.look.background))
        inside = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.drawRoundedRect(inside, self.look.radius, self.look.radius)
        self.draw(painter)
        painter.end()

    def draw(self, painter: QPainter) -> None:
        """What is on the panel, if it is not made of widgets."""


def font(points: float, *, mono: bool = False, bold: bool = False) -> QFont:
    made = QFont([*(MONO if mono else FONT)])
    made.setPointSizeF(points)
    if bold:
        made.setWeight(QFont.Weight.DemiBold)
    return made


def lines_of(text: str, in_font: QFont, width: int) -> list[str]:
    """Plain text broken into lines. Qt's labels would take `<b>` in a file for markup."""
    layout, lines = QTextLayout(text, in_font), list[str]()
    option = QTextOption()
    option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    layout.setTextOption(option)
    layout.beginLayout()
    while (line := layout.createLine()).isValid():
        line.setLineWidth(width)
        line.setPosition(QPointF(0, 0))
        start = _units(text, line.textStart())
        lines.append(text[start : _units(text, line.textStart() + line.textLength())].rstrip())
    layout.endLayout()
    return lines


def _units(text: str, at: int) -> int:
    """Qt counts an emoji as two characters, Python as one."""
    if text.isascii():
        return at
    return len(text.encode("utf-16-le")[: at * 2].decode("utf-16-le", "ignore"))
