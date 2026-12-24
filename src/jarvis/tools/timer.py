"""Tools for timers and reminders."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from typing import Any

from jarvis.timers import Timer, TimerError, Timers, local_now
from jarvis.tools.base import Capability, ToolError, ToolResult

MAX_LABEL_CHARS = 100
_CLOCK = re.compile(r"([01]?\d|2[0-3]):([0-5]\d)")


class SetTimer:
    name = "set_timer"
    description = (
        "Set a timer or a reminder, up to 24 hours ahead. It rings and shows the label. Give "
        "either minutes or at."
    )
    capability = Capability.CONTROL
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "label": {"type": "string", "description": "What it is for, in a few words"},
            "minutes": {"type": "number", "description": "From now, 0.5 is 30 seconds"},
            "at": {"type": "string", "description": "A time of day, 24-hour HH:MM"},
        },
        "required": ["label"],
    }

    def __init__(
        self,
        timers: Timers,
        announce: Callable[[str], None],
        now: Callable[[], datetime] = local_now,
    ) -> None:
        self._timers = timers
        self._announce = announce
        self._now = now

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        label = args.get("label")
        if not isinstance(label, str) or not label.strip():
            label = "Timer"
        label = " ".join(label.split())[:MAX_LABEL_CHARS]
        try:
            timer = self._timers.set(label, self._due(args))
        except TimerError as exc:
            raise ToolError(str(exc)) from exc
        self._announce(f"Timer set for {timer.due:%H:%M:%S}: {timer.label}")
        return ToolResult(f"Set. It rings at {_spoken(timer, self._now())}.", untrusted=False)

    def _due(self, args: Mapping[str, Any]) -> datetime:
        minutes, at = args.get("minutes"), args.get("at")
        if (minutes is None) == (at is None):
            raise ToolError("Give either 'minutes' or 'at'.")
        now = self._now()
        if minutes is not None:
            if isinstance(minutes, bool) or not isinstance(minutes, int | float):
                raise ToolError("'minutes' must be a number")
            try:
                return now + timedelta(minutes=minutes)
            except (OverflowError, ValueError) as exc:
                raise ToolError("'minutes' must be a number of minutes up to 24 hours") from exc
        clock = _CLOCK.fullmatch(at.strip()) if isinstance(at, str) else None
        if clock is None:
            raise ToolError("'at' must be a time like 17:30")
        due = datetime(now.year, now.month, now.day, int(clock[1]), int(clock[2]))
        if due <= now.replace(tzinfo=None):
            due += timedelta(days=1)
        return due.astimezone()


class CancelTimer:
    name = "cancel_timer"
    description = "Cancel a running timer."
    capability = Capability.CONTROL
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {"label": {"type": "string", "description": "Not needed if there is one"}},
    }

    def __init__(self, timers: Timers, announce: Callable[[str], None]) -> None:
        self._timers = timers
        self._announce = announce

    def preview(self, args: Mapping[str, Any]) -> str:
        try:
            timer = self._timers.find(_label(args))
        except TimerError as exc:
            raise ToolError(str(exc)) from exc
        return f"Cancel the timer {timer.label!r}, due at {timer.due:%H:%M:%S}"

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        try:
            timer = self._timers.cancel(_label(args))
        except TimerError as exc:
            raise ToolError(str(exc)) from exc
        self._announce(f"Timer cancelled: {timer.label}")
        return ToolResult(f"Cancelled: {timer.label}.", untrusted=False)


def _label(args: Mapping[str, Any]) -> str | None:
    label = args.get("label")
    return label if isinstance(label, str) else None


def _spoken(timer: Timer, now: datetime) -> str:
    day = "" if timer.due.date() == now.date() else " tomorrow"
    return f"{timer.due:%H:%M}{day}"
