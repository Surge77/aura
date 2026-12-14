"""A scripted voice backend for tests: no network, fully deterministic.

Tests `emit()` server events and inspect what the session `sent`. It also enforces the protocol's
rules that are easy to get wrong in a real client (sending before connecting, after closing), so
those bugs show up in unit tests instead of against the live service.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass
from typing import Any

from aura.voice.base import VoiceEvent


@dataclass(frozen=True)
class Sent:
    """One thing the client sent, in order."""

    kind: str  # "audio" | "end_turn" | "text" | "tool_result"
    payload: Any = None


class NotConnectedError(RuntimeError):
    """The client used the session outside connect()..close()."""


_CLOSED = object()


class FakeBackend:
    def __init__(self) -> None:
        self.sent: list[Sent] = []
        self.connects: list[str | None] = []
        self._queue: asyncio.Queue[object] = asyncio.Queue()
        self._open = False

    # --- test controls -------------------------------------------------------------------

    def emit(self, *events: VoiceEvent) -> None:
        """Queue server events for the client to receive."""
        for event in events:
            self._queue.put_nowait(event)

    def drop_connection(self) -> None:
        """Simulate the server closing the socket: events() ends, sends start failing."""
        self._open = False
        self._queue.put_nowait(_CLOSED)

    def sent_kinds(self) -> list[str]:
        return [s.kind for s in self.sent]

    # --- VoiceBackend ----------------------------------------------------------------------

    async def connect(self, resume_handle: str | None = None) -> None:
        self.connects.append(resume_handle)
        self._open = True

    def _require_open(self) -> None:
        if not self._open:
            raise NotConnectedError("session is not connected")

    async def send_audio(self, pcm: bytes) -> None:
        self._require_open()
        self.sent.append(Sent("audio", pcm))

    async def end_turn(self) -> None:
        self._require_open()
        self.sent.append(Sent("end_turn"))

    async def send_text(self, text: str) -> None:
        self._require_open()
        self.sent.append(Sent("text", text))

    async def send_tool_result(
        self, call_id: str, name: str, result: Mapping[str, Any], *, silent: bool = False
    ) -> None:
        self._require_open()
        payload = {"call_id": call_id, "name": name, "result": dict(result), "silent": silent}
        self.sent.append(Sent("tool_result", payload))

    async def events(self) -> AsyncIterator[VoiceEvent]:
        while True:
            item = await self._queue.get()
            if item is _CLOSED:
                return
            yield item  # type: ignore[misc]  # only VoiceEvents and _CLOSED are queued

    async def close(self) -> None:
        if self._open:
            self._open = False
            self._queue.put_nowait(_CLOSED)
