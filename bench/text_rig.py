"""What the benches with typed questions share."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from pathlib import Path

from aura.audit import entries
from aura.session.events import LinkState
from aura.session.orchestrator import Session
from aura.session.ports import State
from helpers import RecordingSpeaker

CONNECTS_S = 60.0


async def until(predicate: Callable[[], bool]) -> None:
    while not predicate():  # noqa: ASYNC110 - nothing sets an event here
        await asyncio.sleep(0.02)


async def connected(session: Session) -> None:
    """TimeoutError without a connection: AURA then waits for the user, who would wait for it."""
    async with asyncio.timeout(CONNECTS_S):
        await until(lambda: session.link.state is LinkState.READY)


async def settle(session: Session, speaker: RecordingSpeaker) -> None:
    """Until nothing has been going on for a while: after a result AURA speaks again."""
    quiet = time.monotonic()
    async with asyncio.timeout(100):
        while time.monotonic() - quiet < 3:
            speaker.drain()
            session.playback_drained()
            if session.busy or session.dispatcher.pending:
                quiet = time.monotonic()
            elif session.state is not State.IDLE:
                session.hush()  # it was not answered, like noise
            await asyncio.sleep(0.05)


def done(log: Path) -> list[str]:
    """The tools that did what they were asked to, in order, from AURA's own log. What the model
    asked for says less: that may have been refused, or make no sense."""
    return [str(line["tool"]) for line in entries(log) if line["event"] == "done"]
