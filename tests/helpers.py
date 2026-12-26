"""Fakes shared by the session tests (on the path through `pythonpath` in pyproject.toml)."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from jarvis.confirm import Request, Verdict
from jarvis.session.ports import State
from jarvis.tools.base import Capability, ToolResult
from jarvis.voice.base import Picture


async def wait_until(predicate: Callable[[], bool], within_s: float = 2.0) -> None:
    """Yield to the loop until `predicate()` holds; fail the test if it never does."""
    deadline = time.monotonic() + within_s
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError("condition not met in time")
        await asyncio.sleep(0.002)


@dataclass
class ScriptedTool:
    """A tool whose behaviour each test sets: output, delay, failure."""

    name: str = "probe"
    capability: Capability = Capability.READ
    output: str = "ok"
    untrusted: bool = True
    error: bool = False
    delay_s: float = 0.0
    raises: Exception | None = None
    picture: Picture | None = None
    description: str = "A scripted test tool."
    parameters: Mapping[str, Any] = field(default_factory=lambda: {"type": "object"})
    runs: list[Mapping[str, Any]] = field(default_factory=list[Mapping[str, Any]])
    cancelled: int = 0

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        self.runs.append(args)
        try:
            if self.delay_s:
                await asyncio.sleep(self.delay_s)
        except asyncio.CancelledError:
            self.cancelled += 1
            raise
        if self.raises is not None:
            raise self.raises
        return ToolResult(self.output, self.untrusted, self.error, picture=self.picture)


class RecordingSpeaker:
    def __init__(self) -> None:
        self.played: list[bytes] = []
        self.calls: list[str] = []
        self.ducked = False
        self.unplayed = 0
        self._playing = False

    @property
    def playing(self) -> bool:
        return self._playing

    def drain(self) -> None:
        """Everything queued has been heard."""
        self._playing = False

    def play(self, pcm: bytes) -> None:
        self.played.append(pcm)
        self._playing = True

    def flush(self) -> None:
        self.calls.append("flush")
        self._playing = False

    def duck(self) -> None:
        self.calls.append("duck")
        self.ducked = True

    def unduck(self) -> None:
        self.calls.append("unduck")
        self.ducked = False


class RecordingObserver:
    def __init__(self) -> None:
        self.states: list[State] = []
        self.captions: list[tuple[str, str]] = []
        self.notices: list[str] = []

    def on_state(self, state: State) -> None:
        self.states.append(state)

    def on_caption(self, who: str, text: str) -> None:
        self.captions.append((who, text))

    def on_notice(self, text: str) -> None:
        self.notices.append(text)


class RecordingCard:
    def __init__(self) -> None:
        self.requests: list[Request] = []
        self.verdicts: list[Verdict] = []

    def on_request(self, request: Request, timeout_s: float) -> None:
        self.requests.append(request)

    def on_verdict(self, verdict: Verdict) -> None:
        self.verdicts.append(verdict)
