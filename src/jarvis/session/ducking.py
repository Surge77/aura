"""Turning Jarvis down the moment the user might be talking, and back up if they were not."""

from __future__ import annotations

import asyncio

from jarvis.session.ports import Speaker


class Ducker:
    """Stage one of a barge-in (ADR-0015): quiet at once, but undone after `hold_s`."""

    def __init__(self, speaker: Speaker, hold_s: float) -> None:
        self._speaker = speaker
        self._hold_s = hold_s
        self._timer: asyncio.TimerHandle | None = None

    @property
    def active(self) -> bool:
        return self._timer is not None

    def duck(self) -> None:
        self._speaker.duck()
        self.cancel()
        self._timer = asyncio.get_running_loop().call_later(self._hold_s, self.restore)

    def restore(self) -> None:
        self.cancel()
        self._speaker.unduck()

    def cancel(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
