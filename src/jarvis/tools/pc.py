"""How the PC is doing, and its sound."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any

from jarvis.pc import MediaKey, Pc, PcError, Volume
from jarvis.projects import Projects
from jarvis.timers import Timers, local_now
from jarvis.tools.base import Capability, ToolError, ToolResult

_A_DAY = 24 * 60


class PcStatus:
    name = "pc_status"
    description = (
        "The date and time, battery, volume, running timers, and which project is open. Use it "
        "whenever the answer depends on the time or date."
    )
    capability = Capability.READ
    parameters: Mapping[str, Any] = {"type": "object", "properties": {}}

    def __init__(
        self,
        pc: Pc,
        timers: Timers,
        projects: Projects,
        now: Callable[[], datetime] = local_now,
    ) -> None:
        self._pc = pc
        self._timers = timers
        self._projects = projects
        self._now = now

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        now = self._now()
        said = [f"It is {now:%A, %d %B %Y, %H:%M}."]
        said.append(await asyncio.to_thread(self._battery))
        said.append(await asyncio.to_thread(self._volume))
        for timer in self._timers.running:
            minutes = max(0, round((timer.due - now).total_seconds() / 60))
            left = f", in {minutes} minutes" if minutes < _A_DAY else ""
            said.append(f"Timer {timer.label!r}: {timer.when(now)}{left}.")
        said.append(self._projects.described())
        return ToolResult("\n".join(line for line in said if line), untrusted=False)

    def _battery(self) -> str:
        battery = self._pc.battery()
        if battery is None:
            return "No battery, or Windows does not know."
        power = {True: ", plugged in", False: ", in use", None: ""}[battery.plugged_in]
        return f"Battery {battery.percent}%{power}."

    def _volume(self) -> str:
        try:
            return _level(self._pc.volume())
        except PcError:
            return ""


class Sound:
    name = "sound"
    description = (
        "Set the PC's volume, mute it, or control music and videos. play_pause switches between "
        "playing and paused, and you cannot tell which it was."
    )
    capability = Capability.CONTROL
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "volume": {"type": "integer", "description": "0 to 100"},
            "change": {"type": "integer", "description": "Louder or quieter by, e.g. 15 or -15"},
            "mute": {"type": "boolean"},
            "media": {"type": "string", "enum": [str(key) for key in MediaKey]},
        },
    }

    def __init__(self, pc: Pc, announce: Callable[[str], None]) -> None:
        self._pc = pc
        self._announce = announce

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        media, mute = args.get("media"), args.get("mute")
        level, change = _whole(args, "volume"), _whole(args, "change")
        if media is not None and media not in list(MediaKey):
            raise ToolError(f"'media' must be one of {', '.join(MediaKey)}")
        if mute is not None and not isinstance(mute, bool):
            raise ToolError("'mute' must be true or false")
        if media is None and mute is None and level is None and change is None:
            raise ToolError("Say what to do: volume, change, mute or media.")
        done: list[str] = []
        try:
            if media is not None:
                await asyncio.to_thread(self._pc.press_media, MediaKey(media))
                done.append(f"Pressed {str(media).replace('_', '/')}.")
            if (mute, level, change) != (None, None, None):
                done.append(await asyncio.to_thread(self._set, level, change, mute))
        except PcError as exc:
            if done:  # what was done is not undone by what failed after it
                self._announce(" ".join(done))
            raise ToolError(" ".join([*done, str(exc)])) from exc
        self._announce(" ".join(done))
        return ToolResult(" ".join(done), untrusted=False)

    def _set(self, level: int | None, change: int | None, mute: bool | None) -> str:
        if change is not None:
            level = (self._pc.volume().percent if level is None else level) + change
        if level is not None:
            level = min(max(level, 0), 100)
            if mute is None and level > 0:
                mute = False  # "louder" while muted should be heard
        self._pc.set_volume(level, mute)
        try:
            return _level(self._pc.volume())
        except PcError:  # it is set all the same
            return "Volume changed."


def _level(volume: Volume) -> str:
    return f"Volume {volume.percent}%{', muted' if volume.muted else ''}."


def _whole(args: Mapping[str, Any], name: str) -> int | None:
    value = args.get(name)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float) or abs(value) > 1000:
        raise ToolError(f"{name!r} must be a number from -100 to 100")
    return round(value)
