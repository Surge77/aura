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

from jarvis.voice.base import (
    NotConnectedError,
    Picture,
    Reply,
    ResumeRefusedError,
    VoiceEvent,
)

__all__ = ["FakeBackend", "NotConnectedError", "Sent"]


@dataclass(frozen=True)
class Sent:
    """One thing the client sent, in order."""

    # "audio" | "end_turn" | "turn" | "picture" | "picture turn" | "text" | "context"
    # | "tool_result"
    kind: str
    payload: Any = None


@dataclass(frozen=True)
class _Closed:
    """End-of-stream marker, tagged with the connection it ends."""

    connection: int


class FakeBackend:
    def __init__(self) -> None:
        self.sent: list[Sent] = []
        self.connects: list[str | None] = []
        self.compression_triggers: list[int] = []
        self.fail_connects = 0  # the next N connect() calls raise ConnectionError
        self.refuse_handles = False  # like a server that thinks the old connection still lives
        self._queue: asyncio.Queue[object] = asyncio.Queue()
        self._open = False
        self._connection = 0  # bumped on every connect

    # --- test controls -------------------------------------------------------------------

    def emit(self, *events: VoiceEvent) -> None:
        """Queue server events for the client to receive."""
        for event in events:
            self._queue.put_nowait(event)

    def drop_connection(self) -> None:
        """Simulate the server closing the socket: events() ends, sends start failing."""
        self._open = False
        self._queue.put_nowait(_Closed(self._connection))

    def sent_kinds(self) -> list[str]:
        return [s.kind for s in self.sent]

    # --- VoiceBackend ----------------------------------------------------------------------

    async def connect(self, resume_handle: str | None = None) -> None:
        self.connects.append(resume_handle)
        if self.fail_connects > 0:
            self.fail_connects -= 1
            raise ConnectionError("scripted connect failure")
        if self.refuse_handles and resume_handle is not None:
            raise ResumeRefusedError("already connected to an existing client")
        self._connection += 1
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

    async def send_turn(self, pcm: bytes, note: str) -> None:
        self._require_open()
        self.sent.append(Sent("turn", (pcm, note)))

    async def send_picture(self, picture: Picture, *, answer: bool = False) -> None:
        self._require_open()
        self.sent.append(Sent("picture turn" if answer else "picture", picture))

    async def send_text(self, text: str, *, answer: bool = True) -> None:
        self._require_open()
        self.sent.append(Sent("text" if answer else "context", text))

    async def send_tool_result(
        self, call_id: str, name: str, result: Mapping[str, Any], how: Reply = Reply.FINAL
    ) -> None:
        self._require_open()
        payload = {
            "call_id": call_id,
            "name": name,
            "result": dict(result),
            "silent": how is Reply.SILENT,
        }
        if how is Reply.INTERIM:
            payload["interim"] = True
        self.sent.append(Sent("tool_result", payload))

    def set_compression_trigger(self, trigger_tokens: int) -> None:
        self.compression_triggers.append(trigger_tokens)

    async def events(self) -> AsyncIterator[VoiceEvent]:
        """Events of the current connection. A stale close marker from an earlier connection
        (dropped before its stream was read) is skipped rather than ending this stream."""
        while True:
            item = await self._queue.get()
            if isinstance(item, _Closed):
                if item.connection == self._connection:
                    return
                continue
            yield item  # type: ignore[misc]  # only VoiceEvents and _Closed are queued

    async def close(self) -> None:
        if self._open:
            self._open = False
            self._queue.put_nowait(_Closed(self._connection))
