"""Asks the user for a physical yes: a key press for the one action on the screen (ADR-0005).

One request is open at a time and the others wait their turn. A press counts for the request that
was on the screen when the key went down, and only once it has been there long enough to be read:
a press meant for the one before it must not approve its successor. Speech never gets here.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum, StrEnum, auto
from typing import Protocol

TIMEOUT_S = 60.0
SETTLE_S = 0.7


class Verdict(StrEnum):
    APPROVED = "approved"
    DENIED = "denied"
    TIMED_OUT = "timed out"
    WITHDRAWN = "withdrawn"


class Press(Enum):
    """What became of a key press."""

    COUNTED = auto()
    TOO_SOON = auto()
    LATE = auto()  # nothing was open


@dataclass(frozen=True)
class Request:
    shown: str  # exactly what will happen, from the tool's own code and not the model's words
    after_reading: bool = False  # asked for in a turn that read untrusted data


class Card(Protocol):
    """Where the request is shown: the console, and the HUD from M5."""

    def on_request(self, request: Request, timeout_s: float) -> None: ...

    def on_verdict(self, verdict: Verdict) -> None: ...


@dataclass(frozen=True)
class _Open:
    answer: asyncio.Future[Verdict]
    since: float


class Confirmer:
    def __init__(
        self,
        card: Card,
        *,
        timeout_s: float = TIMEOUT_S,
        settle_s: float = SETTLE_S,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.timeout_s = timeout_s
        self._card = card
        self._settle_s = settle_s
        self._clock = clock
        self._turn = asyncio.Lock()  # first come, first shown
        self._open: _Open | None = None

    async def ask(self, request: Request, on_shown: Callable[[], None] = lambda: None) -> Verdict:
        """Show it and wait. Cancelling the caller withdraws the request."""
        async with self._turn:
            verdict = Verdict.WITHDRAWN
            answer = asyncio.get_running_loop().create_future()
            self._card.on_request(request, self.timeout_s)
            self._open = _Open(answer, self._clock())
            try:
                on_shown()
                async with asyncio.timeout(self.timeout_s):
                    verdict = await answer
            except TimeoutError:
                verdict = Verdict.TIMED_OUT
            finally:
                self._open = None
                self._card.on_verdict(verdict)
            return verdict

    def press(self, *, approve: bool, at: float) -> Press:
        """A key went down at `at`, on this confirmer's clock. Call it on the event loop."""
        if self._open is None or self._open.answer.done():
            return Press.LATE
        if approve and at - self._open.since < self._settle_s:
            return Press.TOO_SOON
        self._open.answer.set_result(Verdict.APPROVED if approve else Verdict.DENIED)
        return Press.COUNTED
