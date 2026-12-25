"""The display: shows the panel, the card and the tray icon, each where and when it belongs."""

from __future__ import annotations

import time
from collections.abc import Callable

from PySide6.QtCore import QObject, QRect, QTimer
from PySide6.QtGui import QCursor, QGuiApplication

from jarvis.app.captions import Captions
from jarvis.app.card import RequestCard
from jarvis.app.look import Look
from jarvis.app.tray import Tray
from jarvis.app.view import Controls, View
from jarvis.session.ports import State

LINGER_S = 8.0  # the last words stay this long
_FRAME_MS = 50
_EDGE = 12  # from the taskbar, as Windows' own
_BETWEEN = 8


class Hud(QObject):
    """All of it runs on the thread of the display."""

    def __init__(
        self,
        look: Look,
        *,
        in_pictures: bool = False,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__()
        self._look = look
        self._clock = clock
        self._controls: Controls | None = None
        self._screen = QRect()
        self._changed_at = clock()
        self.view = View()
        self.tray: Tray | None = None
        self.captions = Captions(look, in_pictures=in_pictures)
        self.card = RequestCard(look, self._decide, in_pictures=in_pictures, clock=clock)
        self._frames = QTimer(self)
        self._frames.setInterval(_FRAME_MS)
        self._frames.timeout.connect(self.tick)
        app = QGuiApplication.instance()
        if isinstance(app, QGuiApplication):
            app.screenRemoved.connect(self._arrange)

    def ready(self, controls: Controls) -> None:
        """Jarvis is running."""
        self._controls = controls
        self.card.set_keys(controls.approve_key, controls.deny_key)
        self.tray = Tray(
            self._look,
            controls.talk,
            controls.quit,
            controls.talk_key,
            by_voice=controls.by_voice,
        )
        self.tray.show()

    def show_view(self, view: View) -> None:
        before, self.view = self.view, view
        self._changed_at = self._clock()
        if not (self.captions.isVisible() or self.card.isVisible()):
            self._screen = _where_the_user_is()
        if self.tray is not None:
            self.tray.show_state(view.state)
        if view.asked is None:
            self.card.withdraw()
        elif view.asked != before.asked:
            self.card.show_request(view.asked, self._screen.height() * 2 // 3)
        self.captions.show_view(view, self._clock())
        self._arrange()
        if view.asked is not None:
            self.card.show()
        self.captions.setVisible(not self.captions.empty or view.state is not State.IDLE)
        if self.captions.isVisible():
            self._frames.start()

    def tick(self) -> None:
        """Some twenty times a second while there is something to see, and not at all otherwise."""
        now = self._clock()
        level = self._controls.level_db() if self._controls is not None else 0.0
        self.captions.tick(level, _FRAME_MS / 1000)
        if self.view.state is State.SPEAKING and self.captions.show_view(self.view, now):
            self._arrange()
        resting = self.view.state is State.IDLE and self.view.asked is None
        if resting and now - self._changed_at >= LINGER_S:
            self.captions.hide()
            self._frames.stop()

    def close(self) -> None:
        self._frames.stop()
        self.captions.close()
        self.card.close()
        if self.tray is not None:
            self.tray.hide()
            self.tray.menu.deleteLater()
            self.tray.deleteLater()
        # Now, on this thread: else Python would do it whenever it next looks for garbage.
        for part in (self.captions, self.card, self):
            part.deleteLater()

    def _decide(self, number: int, approve: bool) -> None:
        if self._controls is not None:
            self._controls.decide(number, approve)

    def _arrange(self) -> None:
        """The card at the bottom, where its buttons stay in place; the words above it."""
        if self._screen not in [screen.availableGeometry() for screen in QGuiApplication.screens()]:
            self._screen = _where_the_user_is()  # that one was unplugged, or changed
        bottom = self._screen.bottom() - _EDGE
        if self.view.asked is not None:
            self.card.move(self._left(self.card.width()), bottom - self.card.height())
            bottom -= self.card.height() + _BETWEEN
        self.captions.move(self._left(self.captions.width()), bottom - self.captions.height())

    def _left(self, width: int) -> int:
        return self._screen.center().x() - width // 2


def _where_the_user_is() -> QRect:
    screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
    return screen.availableGeometry()
