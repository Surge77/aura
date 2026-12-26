"""Tools for timers and reminders."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from datetime import date, datetime, timedelta
from typing import Any

from jarvis.timers import MAX_AHEAD, TimerError, Timers, local_now
from jarvis.tools.base import Capability, ToolError, ToolResult

MAX_LABEL_CHARS = 100
_CLOCK = re.compile(r"([01]?\d|2[0-3]):([0-5]\d)")
_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


class SetTimer:
    name = "set_timer"
    description = (
        "Set a timer or a reminder, up to a year ahead. It rings and shows the label, also after a "
        "restart. Give either minutes or at."
    )
    capability = Capability.CONTROL
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "label": {"type": "string", "description": "What it is for, in a few words"},
            "minutes": {"type": "number", "description": "From now, 0.5 is 30 seconds"},
            "at": {"type": "string", "description": "A time of day, 24-hour HH:MM"},
            "day": {
                "type": "string",
                "description": "With at: today, tomorrow, a weekday or YYYY-MM-DD. Default: the "
                "next time it is that late",
            },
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
        when = timer.when(self._now())
        self._announce(f"Timer set for {when}: {timer.label}")
        return ToolResult(f"Set. It rings at {when}.", untrusted=False)

    def _due(self, args: Mapping[str, Any]) -> datetime:
        minutes, at, day = args.get("minutes"), args.get("at"), args.get("day")
        if (minutes is None) == (at is None):
            raise ToolError("Give either 'minutes' or 'at'. For a day, ask the user at what time.")
        now = self._now()
        if minutes is not None:
            return _in(now, minutes)
        clock = _CLOCK.fullmatch(at.strip()) if isinstance(at, str) else None
        if clock is None:
            raise ToolError("'at' must be a time like 17:30")
        on = now.date() if day is None else _day(day, now.date())
        due = datetime(on.year, on.month, on.day, int(clock[1]), int(clock[2]))
        if due <= now.replace(tzinfo=None):
            if day is None:
                due += timedelta(days=1)
            elif str(day).strip().casefold() in _WEEKDAYS:
                due += timedelta(days=7)  # "on Friday", said on a Friday evening
        return due.astimezone()


def _in(now: datetime, minutes: object) -> datetime:
    if isinstance(minutes, bool) or not isinstance(minutes, int | float):
        raise ToolError("'minutes' must be a number")
    try:
        return now + timedelta(minutes=minutes)
    except (OverflowError, ValueError) as exc:
        raise ToolError(f"'minutes' must be a number up to {MAX_AHEAD.days} days") from exc


def _day(said: object, today: date) -> date:
    """The next one that is called that, today included."""
    name = said.strip().casefold() if isinstance(said, str) else ""
    if name in ("today", "tomorrow"):
        return today + timedelta(days=name == "tomorrow")
    if name in _WEEKDAYS:
        return today + timedelta(days=(_WEEKDAYS.index(name) - today.weekday()) % 7)
    try:
        return date.fromisoformat(name)
    except ValueError as exc:
        raise ToolError("'day' must be today, tomorrow, a weekday or a date YYYY-MM-DD") from exc


class CancelTimer:
    name = "cancel_timer"
    description = "Cancel a running timer or reminder."
    capability = Capability.CONTROL
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {"label": {"type": "string", "description": "Not needed if there is one"}},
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

    def preview(self, args: Mapping[str, Any]) -> str:
        try:
            timer = self._timers.find(_label(args))
        except TimerError as exc:
            raise ToolError(str(exc)) from exc
        return f"Cancel the timer {timer.label!r}, due at {timer.when(self._now())}"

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
