"""What the benches with typed questions share."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path

from aura.audit import entries
from aura.session.events import LinkState
from aura.session.orchestrator import Session

CONNECTS_S = 60.0


async def until(predicate: Callable[[], bool]) -> None:
    while not predicate():  # noqa: ASYNC110 - nothing sets an event here
        await asyncio.sleep(0.02)


async def connected(session: Session) -> None:
    """TimeoutError without a connection: AURA then waits for the user, who would wait for it."""
    async with asyncio.timeout(CONNECTS_S):
        await until(lambda: session.link.state is LinkState.READY)


def done(log: Path) -> list[str]:
    """The tools that did what they were asked to, in order, from AURA's own log. What the model
    asked for says less: that may have been refused, or make no sense."""
    return [str(line["tool"]) for line in entries(log) if line["event"] == "done"]
