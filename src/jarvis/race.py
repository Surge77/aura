"""Asking several services the same thing, when any of them may hang."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Sequence

from jarvis.online import OnlineError


async def first_answer[T](asks: Sequence[Callable[[], Awaitable[T]]], after_s: float) -> T:
    """The next is asked as soon as one fails, or if there is no answer after `after_s`. The first
    answer counts. The last OnlineError if there is none."""
    problem = OnlineError("Nobody was asked.")
    waiting = list(asks)
    running: set[asyncio.Future[T]] = set()
    try:
        while waiting or running:
            if waiting:
                running.add(asyncio.ensure_future(waiting.pop(0)()))
            done, running = await asyncio.wait(
                running,
                timeout=after_s if waiting else None,
                return_when=asyncio.FIRST_COMPLETED,
            )
            for one in done:
                try:
                    return one.result()
                except OnlineError as exc:
                    problem = exc
        raise problem
    finally:
        for one in running:
            one.cancel()
