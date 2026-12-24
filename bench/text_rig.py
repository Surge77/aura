"""What the benches with typed questions share."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from helpers import RecordingSpeaker
from jarvis.audit import entries
from jarvis.session.events import LinkState
from jarvis.session.orchestrator import Session
from jarvis.session.ports import State

CONNECTS_S = 60.0
BOTH = "edit_and_test"


async def until(predicate: Callable[[], bool]) -> None:
    while not predicate():  # noqa: ASYNC110 - nothing sets an event here
        await asyncio.sleep(0.02)


async def connected(session: Session) -> None:
    """TimeoutError without a connection: Jarvis then waits for the user, who would wait for it."""
    async with asyncio.timeout(CONNECTS_S):
        await until(lambda: session.link.state is LinkState.READY)


def dropped(session: Session) -> bool:
    """Was the connection lost? What that cuts off is not asked for again. Jarvis also reconnects
    on purpose, between two turns, and that cuts off nothing."""
    return any(attempt.reason == "dropped" for attempt in session.link.attempts)


async def settle(session: Session, speaker: RecordingSpeaker) -> None:
    """Until nothing has been going on for a while: after a result Jarvis speaks again."""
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


def retested(log: Path) -> bool:
    """Was a test run allowed after the last change, and did it get to its end? One that was going
    on during the change may have tested the old code."""
    lines = list(entries(log))
    changes = [
        n
        for n, line in enumerate(lines)
        if _is(line, "done", "edit_file") or _is(line, "half done", BOTH)
    ]
    if not changes:
        return False
    after, call = lines[changes[-1] :], lines[changes[-1]]["call"]
    if any(_is(line, "done", BOTH) and line["call"] == call for line in after):
        return True
    allowed = {line["call"] for line in after if _is(line, "approved", "run_tests")}
    return any(_is(line, "done", "run_tests") and line["call"] in allowed for line in after)


def _is(line: Mapping[str, Any], event: str, tool: str) -> bool:
    return line["event"] == event and line.get("tool") == tool


def done(log: Path) -> list[str]:
    """The tools that did what they were asked to, in order, from Jarvis's own log. What the model
    asked for says less: that may have been refused, or make no sense."""
    return [str(line["tool"]) for line in entries(log) if line["event"] == "done"]
