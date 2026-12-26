"""Locking the PC, sending it to sleep and, without limits, turning it off (ADR-0049)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from functools import partial
from typing import Any

from jarvis.pc import Pc, PcError
from jarvis.tools.base import Capability, ToolError, ToolResult

SOON_S = 4.0  # time for "good night", and for a second call to be known as one
OFF_S = 10.0  # and to say "stop" to what cannot be undone
_LOCK, _SLEEP, _CANCEL = "lock", "sleep", "cancel"
_OFF = {"shut_down": "shuts down", "restart": "restarts"}


class Rest:
    name = "rest"
    capability = Capability.CONTROL

    def __init__(
        self,
        pc: Pc,
        announce: Callable[[str], None],
        *,
        soon_s: float = SOON_S,
        off_s: float = OFF_S,
        off: bool = False,  # whether it may turn the PC off
    ) -> None:
        self._pc = pc
        self._announce = announce
        self._soon_s, self._off_s = soon_s, off_s
        self._soon: asyncio.Task[None] | None = None
        self._what = ""
        self._actions = (_LOCK, _SLEEP, *(_OFF if off else ()), _CANCEL)
        can = (
            "Lock the PC, send it to sleep, shut it down or restart it."
            if off
            else "Lock the PC, or send it to sleep. It cannot shut down or restart."
        )
        self.description = f"{can} With cancel, what is about to happen does not."
        self.parameters: Mapping[str, Any] = {
            "type": "object",
            "properties": {"action": {"type": "string", "enum": [*self._actions]}},
            "required": ["action"],
        }

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        action = args.get("action")
        if action not in self._actions:
            raise ToolError(f"'action' must be one of {', '.join(self._actions)}")
        if action == _LOCK:
            try:
                await asyncio.to_thread(self._pc.lock)
            except PcError as exc:
                raise ToolError(str(exc)) from exc
            self._announce("Locked the PC")
            return ToolResult("It is locked.", untrusted=False)
        if action == _CANCEL:
            return self._cancel()
        if action == _SLEEP:
            return self._begin("goes to sleep", self._soon_s, self._pc.sleep)
        off = partial(self._pc.shut_down, restart=action == "restart")
        return self._begin(_OFF[str(action)], self._off_s, off)

    def _begin(self, what: str, wait_s: float, act: Callable[[], None]) -> ToolResult:
        if self._soon is None or self._soon.done():
            self._what = what
            self._soon = asyncio.create_task(self._after(wait_s, act), name="rest")
            self._announce(f"The PC {what} in {wait_s:g} seconds")
        return ToolResult(f"It {self._what} in a few seconds.", untrusted=False)

    def _cancel(self) -> ToolResult:
        if self._soon is None or self._soon.done():
            raise ToolError("Nothing is about to happen.")
        self._soon.cancel()
        self._announce("The PC stays on")
        return ToolResult("It stays on.", untrusted=False)

    async def _after(self, wait_s: float, act: Callable[[], None]) -> None:
        await asyncio.sleep(wait_s)
        try:
            await asyncio.to_thread(act)
        except PcError as exc:
            self._announce(str(exc))
