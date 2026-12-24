"""Tokens billed in the last minute, measured against the free tier's per-minute cap (ADR-0017).

Compression keeps each turn's prompt small, but three quick turns can still bill more than the
cap in one minute. The meter sums what the service reports per turn over a sliding window, so
Jarvis can tighten compression early and refuse a turn the service would reject anyway.
"""

from __future__ import annotations

import math
import time
from collections import deque
from collections.abc import Callable

FREE_TIER_TOKENS_PER_MINUTE = 65_000


class QuotaMeter:
    def __init__(
        self,
        limit: int = FREE_TIER_TOKENS_PER_MINUTE,
        *,
        window_s: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if limit <= 0:
            raise ValueError("limit must be positive")
        self.limit = limit
        self._window_s = window_s
        self._clock = clock
        self._spent: deque[tuple[float, int]] = deque()

    def _prune(self) -> float:
        now = self._clock()
        while self._spent and self._spent[0][0] <= now - self._window_s:
            self._spent.popleft()
        return now

    def record(self, tokens: int) -> None:
        if tokens > 0:
            self._spent.append((self._prune(), tokens))

    def used(self) -> int:
        self._prune()
        return sum(tokens for _, tokens in self._spent)

    def fraction(self) -> float:
        return self.used() / self.limit

    def can_afford(self, tokens: int) -> bool:
        """Would a request costing `tokens` more stay within the cap?"""
        return self.used() + tokens <= self.limit

    def seconds_until_affordable(self, tokens: int) -> float:
        """How long until `can_afford(tokens)`: 0.0 if it already is, `math.inf` if never."""
        if tokens > self.limit:
            return math.inf
        now = self._prune()
        excess = self.used() + tokens - self.limit
        if excess <= 0:
            return 0.0
        for at, spent in self._spent:  # oldest first: they leave the window first
            excess -= spent
            if excess <= 0:
                return max(0.0, at + self._window_s - now)
        raise AssertionError("unreachable: an empty window affords anything within the limit")
