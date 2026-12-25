"""One picture of the user's screen, because the model asks for it (ADR-0041)."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any

from jarvis.look import Eye
from jarvis.pc import PcError
from jarvis.tools.base import Capability, ToolError, ToolResult
from jarvis.tools.repeat import Repeat


class LookAtScreen:
    name = "look_at_screen"
    description = (
        "See the user's screen as it is now. The picture reaches you right after this call. For "
        'when they ask what is on their screen, or about "this", "here" or "that error".'
    )
    capability = Capability.SCREEN
    parameters: Mapping[str, Any] = {"type": "object", "properties": {}}

    def __init__(self, eye: Eye) -> None:
        self._eye = eye
        self._repeat = Repeat()

    def preview(self, args: Mapping[str, Any]) -> str:
        return "Take one picture of your screen as it is now, and send it to Google"

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        if self._repeat.is_one(self.name):
            return ToolResult("You have just got the picture.", untrusted=False)
        self._repeat.done(self.name)
        try:
            picture = await asyncio.to_thread(self._eye.take)
        except PcError as exc:
            self._repeat = Repeat()
            raise ToolError(f"No picture taken. {exc}") from exc
        return ToolResult("The picture comes next.", untrusted=False, picture=picture)
