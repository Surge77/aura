"""Locking the PC and sending it to sleep."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from typing import Any

from jarvis.pc import Pc, PcError
from jarvis.tools.base import Capability, ToolError, ToolResult

SOON_S = 4.0  # time for "good night", and for a second call to be known as one
_ACTIONS = ("lock", "sleep")


class Rest:
    name = "rest"
    description = "Lock the PC, or send it to sleep. It cannot shut down or restart."
    capability = Capability.CONTROL
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {"action": {"type": "string", "enum": [*_ACTIONS]}},
        "required": ["action"],
    }

    def __init__(self, pc: Pc, announce: Callable[[str], None], *, soon_s: float = SOON_S) -> None:
        self._pc = pc
        self._announce = announce
        self._soon_s = soon_s
        self._sleeping: asyncio.Task[None] | None = None

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        action = args.get("action")
        if action == "lock":
            try:
                await asyncio.to_thread(self._pc.lock)
            except PcError as exc:
                raise ToolError(str(exc)) from exc
            self._announce("Locked the PC")
            return ToolResult("It is locked.", untrusted=False)
        if action != "sleep":
            raise ToolError(f"'action' must be {' or '.join(_ACTIONS)}")
        if self._sleeping is None or self._sleeping.done():
            self._sleeping = asyncio.create_task(self._sleep(), name="sleep")
            self._announce("The PC goes to sleep")
        return ToolResult("It goes to sleep in a few seconds.", untrusted=False)

    async def _sleep(self) -> None:
        await asyncio.sleep(self._soon_s)
        try:
            await asyncio.to_thread(self._pc.sleep)
        except PcError as exc:
            self._announce(str(exc))
