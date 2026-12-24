"""Timers and reminders. They live as long as Jarvis runs.

The time left is worked out from the clock again and again, not slept through in one piece: a
laptop that was closed meanwhile rings as soon as it wakes up, and a corrected clock counts.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from jarvis.names import find_only

MAX_TIMERS = 20
MAX_AHEAD = timedelta(hours=24)
_LOOK_S = 15.0


class TimerError(Exception):
    """The timer cannot be set or found. The message is fit to show the user."""


@dataclass(frozen=True)
class Timer:
    label: str
    due: datetime


def local_now() -> datetime:
    return datetime.now().astimezone()


class Timers:
    def __init__(
        self,
        ring: Callable[[Timer], None],
        now: Callable[[], datetime] = local_now,
        *,
        look_s: float = _LOOK_S,
    ) -> None:
        self._ring = ring
        self._now = now
        self._look_s = look_s
        self._tasks: dict[Timer, asyncio.Task[None]] = {}

    @property
    def running(self) -> list[Timer]:
        return sorted(self._tasks, key=lambda timer: timer.due)

    def set(self, label: str, due: datetime) -> Timer:
        ahead = due - self._now()
        if ahead <= timedelta(0):
            raise TimerError("That time has already passed.")
        if ahead > MAX_AHEAD:
            raise TimerError("A timer can be at most 24 hours ahead.")
        timer = Timer(label, due)
        if timer in self._tasks:
            return timer
        if len(self._tasks) >= MAX_TIMERS:
            raise TimerError(f"There are already {MAX_TIMERS} timers.")
        self._tasks[timer] = asyncio.create_task(self._wait(timer), name="timer")
        return timer

    def find(self, label: str | None) -> Timer:
        """The one timer `label` names, or the only one there is."""
        running = self.running
        if not running:
            raise TimerError("No timer is running.")
        found = find_only(label, ((t.label, t) for t in running), spare_words=5) if label else None
        timer = found.item if found else running[0] if len(running) == 1 else None
        if timer is None:
            listed = "; ".join(f"{t.label} at {t.due:%H:%M}" for t in running)
            raise TimerError(f"It is not clear which timer. Running: {listed}.")
        return timer

    def cancel(self, label: str | None) -> Timer:
        timer = self.find(label)
        self._tasks.pop(timer).cancel()
        return timer

    def stop(self) -> list[Timer]:
        """Jarvis is quitting. Returns the timers that will not ring."""
        lost = self.running
        for task in self._tasks.values():
            task.cancel()
        self._tasks.clear()
        return lost

    async def _wait(self, timer: Timer) -> None:
        while (left := (timer.due - self._now()).total_seconds()) > 0:  # noqa: ASYNC110 - no event: the clock
            await asyncio.sleep(min(left, self._look_s))
        del self._tasks[timer]
        self._ring(timer)
