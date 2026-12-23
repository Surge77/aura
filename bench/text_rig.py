"""What the benches with typed questions share."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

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


def retested(log: Path) -> bool:
    """Was a test run allowed after the last change, and did it get to its end? One that was going
    on during the change may have tested the old code."""
    lines = list(entries(log))
    changes = [n for n, line in enumerate(lines) if _is(line, "done", "edit_file")]
    if not changes:
        return False
    after = lines[changes[-1] :]
    allowed = {line["call"] for line in after if _is(line, "approved", "run_tests")}
    return any(_is(line, "done", "run_tests") and line["call"] in allowed for line in after)


def _is(line: Mapping[str, Any], event: str, tool: str) -> bool:
    return line["event"] == event and line.get("tool") == tool


def done(log: Path) -> list[str]:
    """The tools that did what they were asked to, in order, from AURA's own log. What the model
    asked for says less: that may have been refused, or make no sense."""
    return [str(line["tool"]) for line in entries(log) if line["event"] == "done"]
