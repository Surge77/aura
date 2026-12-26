"""`jarvis talk` with a display: Qt has the main thread, and Jarvis a second one (ADR-0035).

Qt wants the main thread, and Jarvis's event loop must not wait for anything that is drawn. Nothing
is shared: views go to the display as signals, and the other way everything goes through
`Controls`, which can be called from any thread.
"""

from __future__ import annotations

import asyncio
import os
import signal
import threading
from collections.abc import Callable, Coroutine
from typing import Any

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication

from jarvis.app.hud import Hud
from jarvis.app.look import DARK, LIGHT
from jarvis.app.view import Watching

_CTRL_C = 130
_LISTEN_MS = 200  # Python handles Ctrl+C only between two steps of its own


class _Bridge(QObject):
    """Its signals arrive on the thread of the display, whichever thread sends them."""

    changed = Signal(object)
    ready = Signal(object)
    ended = Signal()


class Core:
    """Jarvis's event loop on a thread of its own."""

    def __init__(self, main: Callable[[], Coroutine[Any, Any, None]], ended: Callable[[], None]):
        self._main = main
        self._ended = ended
        self._lock = threading.Lock()
        self.stopped = False
        self._cancel: Callable[[], object] | None = None
        self.failure: BaseException | None = None
        self.thread = threading.Thread(target=self._run, name="jarvis")

    def stop(self) -> None:
        """From any thread, at any time. Jarvis then closes what it has open."""
        with self._lock:
            self.stopped = True
            if self._cancel is not None:
                self._cancel()
                self._cancel = None

    def _run(self) -> None:
        try:
            asyncio.run(self._cancellable())
        except asyncio.CancelledError:
            pass
        except BaseException as exc:  # it is raised again where the user sees it
            self.failure = exc
        finally:
            self._ended()

    async def _cancellable(self) -> None:
        loop, task = asyncio.get_running_loop(), asyncio.current_task()
        assert task is not None  # noqa: S101 - asyncio.run makes one
        with self._lock:
            if self.stopped:
                return
            self._cancel = lambda: loop.call_soon_threadsafe(task.cancel)
        try:
            await self._main()
        finally:
            with self._lock:
                self._cancel = None


def run(main: Callable[[Watching], Coroutine[Any, Any, None]], *, in_pictures: bool) -> None:
    """Until Jarvis ends, by itself, by Ctrl+C or from the tray. Raises what `main` raises."""
    made = QApplication.instance()
    app = made if isinstance(made, QApplication) else QApplication(["jarvis"])
    app.setQuitOnLastWindowClosed(False)
    light = app.styleHints().colorScheme() is Qt.ColorScheme.Light
    hud, bridge = Hud(LIGHT if light else DARK, in_pictures=in_pictures), _Bridge()
    bridge.changed.connect(hud.show_view)
    bridge.ready.connect(hud.ready)
    bridge.ended.connect(app.quit)
    eyes = Watching(bridge.changed.emit, bridge.ready.emit)
    core = Core(lambda: main(eyes), bridge.ended.emit)

    def interrupted(*_: object) -> None:
        if core.stopped:  # it is taking too long, and its thread cannot be ended from here
            print("Ended without tidying up.", flush=True)
            os._exit(_CTRL_C)
        core.stop()

    before = signal.signal(signal.SIGINT, interrupted)
    awake = QTimer()
    awake.timeout.connect(_nothing)
    awake.start(_LISTEN_MS)
    core.thread.start()
    try:
        app.exec()
    finally:
        core.stop()
        core.thread.join()
        awake.stop()
        hud.close()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        signal.signal(signal.SIGINT, before)
    if core.failure is not None:
        raise core.failure


def _nothing() -> None:
    """Lets Python run."""
