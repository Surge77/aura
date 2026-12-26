"""The calls of one turn of the model, whose results it gets as one thing to answer (ADR-0033)."""

from __future__ import annotations

import asyncio
import contextlib

HOLD_S = 10.0  # the end of a turn follows its calls at once; if it is lost, go on without


class Batch:
    def __init__(self) -> None:
        self._over = asyncio.Event()  # the model's turn: no more calls will come
        self._open: set[str] = set()  # calls that have not been answered
        self._fewer = asyncio.Event()

    def add(self, call_id: str) -> None:
        self._open.add(call_id)

    def leave(self, call_id: str) -> None:
        """Nobody waits for this one any more."""
        self._open.discard(call_id)
        self._fewer.set()

    def close(self) -> None:
        self._over.set()

    async def complete(self) -> None:
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(HOLD_S):
                await self._over.wait()

    async def others(self, call_id: str) -> None:
        """Until this call is the only one left. What answers a picture is to know the rest."""
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(HOLD_S):
                while self._open - {call_id}:
                    self._fewer.clear()
                    await self._fewer.wait()

    def is_last(self, call_id: str) -> bool:
        """Answers this call. Was it the last one? Send its result before anything else happens."""
        self.leave(call_id)
        return not self._open
