"""Timers and reminders. They are kept in a file, so they outlive Jarvis and a restart of the PC.

The time left is worked out from the clock again and again, not slept through in one piece: a
laptop that was closed meanwhile rings as soon as it wakes up, and a corrected clock counts.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, cast

from jarvis.files import write_whole
from jarvis.names import find_only

log = logging.getLogger(__name__)

MAX_TIMERS = 50
MAX_AHEAD = timedelta(days=366)
_LOOK_S = 15.0


def default_path(environ: Mapping[str, str] = os.environ) -> Path:
    base = environ.get("APPDATA")
    return (Path(base) if base else Path.home() / ".config") / "jarvis" / "timers.json"


class TimerError(Exception):
    """The timer cannot be set or found. The message is fit to show the user."""


@dataclass(frozen=True)
class Timer:
    label: str
    due: datetime

    def when(self, now: datetime) -> str:
        """17:30, 09:00 tomorrow, 09:00 on Friday, 1 January 2027."""
        days = (self.due.date() - now.date()).days
        day = {0: "", 1: " tomorrow", -1: " yesterday"}.get(days)
        if day is None:
            year = f" {self.due.year}" if self.due.year != now.year else ""
            day = f" on {self.due:%A}, {self.due.day} {self.due:%B}{year}"
        return f"{self.due:%H:%M}{day}"


def local_now() -> datetime:
    return datetime.now().astimezone()


class Timers:
    def __init__(
        self,
        ring: Callable[[Timer], None],
        now: Callable[[], datetime] = local_now,
        *,
        path: Path | None = None,  # without it, they end with Jarvis
        look_s: float = _LOOK_S,
    ) -> None:
        self._ring = ring
        self._now = now
        self._path = path
        self._look_s = look_s
        self._tasks: dict[Timer, asyncio.Task[None]] = {}

    @property
    def running(self) -> list[Timer]:
        return sorted(self._tasks, key=lambda timer: timer.due)

    def restore(self) -> list[Timer]:
        """Take up those of the last time. Returns the ones that came due meanwhile, which do not
        ring any more. TimerError if the file cannot be read: it is kept under another name."""
        if self._path is None:
            return []
        try:
            timers = _parsed(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as exc:
            where = _set_aside(self._path)
            raise TimerError(f"Cannot read your timers. {where}") from exc
        now = self._now()
        missed = [timer for timer in timers if timer.due <= now]
        for timer in timers:
            if timer.due > now:
                self._start(timer)
        if missed:
            try:
                self._save()
            except TimerError as exc:
                log.warning("%s", exc)
        return missed

    def set(self, label: str, due: datetime) -> Timer:
        ahead = due - self._now()
        if ahead <= timedelta(0):
            raise TimerError("That time has already passed.")
        if ahead > MAX_AHEAD:
            raise TimerError("A timer can be at most a year ahead.")
        timer = Timer(label, due)
        if timer in self._tasks:
            return timer
        if len(self._tasks) >= MAX_TIMERS:
            raise TimerError(f"There are already {MAX_TIMERS} timers.")
        self._start(timer)
        try:
            self._save()
        except TimerError:
            self._tasks.pop(timer).cancel()  # one that would be forgotten is no reminder
            raise
        return timer

    def find(self, label: str | None) -> Timer:
        """The one timer `label` names, or the only one there is."""
        running = self.running
        if not running:
            raise TimerError("No timer is running.")
        found = find_only(label, ((t.label, t) for t in running), spare_words=5) if label else None
        timer = found.item if found else running[0] if len(running) == 1 else None
        if timer is None:
            listed = "; ".join(f"{t.label} at {t.when(self._now())}" for t in running)
            raise TimerError(f"It is not clear which timer. Running: {listed}.")
        return timer

    def cancel(self, label: str | None) -> Timer:
        timer = self.find(label)
        self._tasks.pop(timer).cancel()
        try:
            self._save()
        except TimerError as exc:
            raise TimerError(f"It is off, but comes back when Jarvis restarts. {exc}") from exc
        return timer

    def stop(self) -> list[Timer]:
        """Jarvis is quitting. Returns the timers that were running: they stay in the file."""
        kept = self.running
        for task in self._tasks.values():
            task.cancel()
        self._tasks.clear()
        return kept

    def _start(self, timer: Timer) -> None:
        self._tasks[timer] = asyncio.create_task(self._wait(timer), name="timer")

    async def _wait(self, timer: Timer) -> None:
        while (left := (timer.due - self._now()).total_seconds()) > 0:  # noqa: ASYNC110 - no event: the clock
            await asyncio.sleep(min(left, self._look_s))
        del self._tasks[timer]
        self._ring(timer)
        try:
            self._save()  # after it: a crash in between rings twice rather than never
        except TimerError as exc:
            log.warning("%s", exc)

    def _save(self) -> None:
        if self._path is None:
            return
        rows = [{"label": t.label, "due": t.due.isoformat()} for t in self.running]
        try:
            write_whole(self._path, json.dumps(rows, ensure_ascii=False, indent=1) + "\n")
        except OSError as exc:
            raise TimerError(f"Cannot save it in {self._path}: {exc.strerror}.") from exc


def _set_aside(path: Path) -> str:
    aside = path.with_suffix(".unreadable")
    try:
        path.replace(aside)
    except OSError:
        return f"The file is {path}."
    return f"The file is now {aside}."


def _parsed(text: str) -> list[Timer]:
    """ValueError if it is not what `_save` writes."""
    rows: Any = json.loads(text)
    if not isinstance(rows, list):
        raise ValueError("not a list")
    timers: list[Timer] = []
    for row in cast("list[Any]", rows):
        try:
            label, due = row["label"], datetime.fromisoformat(row["due"])
        except (KeyError, TypeError) as exc:
            raise ValueError("not a timer") from exc
        if not isinstance(label, str) or due.tzinfo is None:
            raise ValueError("not a timer")
        timers.append(Timer(label, due.astimezone()))
    return timers
