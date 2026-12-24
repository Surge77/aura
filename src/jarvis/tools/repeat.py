"""The model sometimes asks for the same thing twice, a moment apart, for one request of the user:
3 of 15 apps were opened twice. The second time must not open a second window."""

from __future__ import annotations

import time
from collections.abc import Callable

WITHIN_S = 3.0


class Repeat:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._last: tuple[str, float] | None = None

    def is_one(self, what: str) -> bool:
        """Was exactly this done a moment ago?"""
        return self._last is not None and self._last[0] == what and self._recent(self._last[1])

    def done(self, what: str) -> None:
        self._last = (what, self._clock())

    def _recent(self, at: float) -> bool:
        return self._clock() - at < WITHIN_S
