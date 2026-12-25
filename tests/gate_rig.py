"""A gate with a card, a log and a dispatcher, for tests from the tool call to the result."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from helpers import RecordingCard, ScriptedTool, wait_until
from jarvis.audit import AuditLog, entries
from jarvis.confirm import Confirmer
from jarvis.gate import Gate
from jarvis.policy import Policy
from jarvis.session.answer import Answer
from jarvis.session.dispatch import ToolDispatcher
from jarvis.tools.base import Capability, Tool, ToolRegistry
from jarvis.voice.base import Reply, ToolCall

LATER = 1e12  # a press long after any request was shown


@dataclass
class Desk:
    dispatcher: ToolDispatcher
    gate: Gate
    log: AuditLog
    card: RecordingCard
    act: ScriptedTool
    warnings: list[str]
    policy: Policy
    hold: asyncio.Event | None = None  # results wait for it
    told: list[str] = field(default_factory=list[str])  # that the request waits for the key
    results: dict[str, tuple[Mapping[str, Any], bool]] = field(
        default_factory=dict[str, tuple[Mapping[str, Any], bool]]
    )

    def call(self, call_id: str, name: str = "act", **args: Any) -> None:
        self.dispatcher.submit(ToolCall(call_id, name, args), generation=1)
        self.dispatcher.turn_over()

    async def shown(self, count: int = 1) -> None:
        await wait_until(lambda: len(self.card.requests) == count)

    async def result(self, call_id: str, within_s: float = 2.0) -> tuple[Mapping[str, Any], bool]:
        await wait_until(lambda: call_id in self.results, within_s)
        return self.results[call_id]

    def events(self) -> list[str]:
        return [e["event"] for e in entries(self.log.path)]


def make(
    tmp_path: Path,
    *more: Tool,
    timeout_s: float = 5.0,
    tool_timeout_s: float = 5.0,
    log: Path | None = None,
) -> Desk:
    card, warnings = RecordingCard(), list[str]()
    act = ScriptedTool("act", Capability.EXECUTE, untrusted=False)
    registry = ToolRegistry()
    for tool in (act, ScriptedTool("look"), ScriptedTool("note", Capability.NOTES), *more):
        registry.register(tool)
    audit = AuditLog(log or tmp_path / "log" / "audit.jsonl")
    confirmer = Confirmer(card, timeout_s=timeout_s)
    policy = Policy(tmp_path)
    gate = Gate(policy, confirmer=confirmer, audit=audit, warn=warnings.append)

    async def send(_: int, answer: Answer) -> bool:
        if answer.how is Reply.INTERIM:
            desk.told.append(answer.call_id)
            return True
        if desk.hold is not None:
            await desk.hold.wait()
        desk.results[answer.call_id] = (answer.result, answer.silent)
        return True

    dispatcher = ToolDispatcher(registry, gate, send, timeout_s=tool_timeout_s)
    desk = Desk(dispatcher, gate, audit, card, act, warnings, policy)
    return desk
