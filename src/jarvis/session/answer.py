"""What the model gets for one of its tool calls."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from jarvis.voice.base import Picture, Reply, VoiceBackend


@dataclass(frozen=True)
class Answer:
    call_id: str
    name: str
    result: Mapping[str, Any]
    how: Reply = Reply.FINAL
    picture: Picture | None = None  # a turn of its own, for the model to answer (ADR-0041)

    @property
    def silent(self) -> bool:
        """The model is not to speak about it."""
        return self.how is Reply.SILENT and self.picture is None

    async def send_to(self, backend: VoiceBackend) -> None:
        # With a picture, only that is answered: else the model speaks before it has seen it.
        how = Reply.SILENT if self.picture else self.how
        await backend.send_tool_result(self.call_id, self.name, self.result, how)
        if self.picture is not None:
            await backend.send_picture(self.picture, answer=True)
