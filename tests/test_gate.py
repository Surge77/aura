"""From a tool call to the user's key and the log (ADR-0005, ADR-0027)."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from aura.audit import AuditLog, entries, verify
from aura.confirm import Confirmer, Verdict
from aura.gate import Gate
from aura.policy import Policy
from aura.session.dispatch import CANCELLED, RUNNING, WAITING, ToolDispatcher
from aura.tools.base import Capability, ToolError, ToolRegistry
from aura.voice.base import Reply, ToolCall
from helpers import RecordingCard, ScriptedTool, wait_until

LATER = 1e12  # a press long after any request was shown


@dataclass
class Desk:
    dispatcher: ToolDispatcher
    gate: Gate
    log: AuditLog
    card: RecordingCard
    act: ScriptedTool
    warnings: list[str]
    told: list[str] = field(default_factory=list[str])  # that the request waits for the key
    results: dict[str, tuple[Mapping[str, Any], bool]] = field(
        default_factory=dict[str, tuple[Mapping[str, Any], bool]]
    )

    def call(self, call_id: str, name: str = "act", **args: Any) -> None:
        self.dispatcher.submit(ToolCall(call_id, name, args), generation=1)

    async def shown(self, count: int = 1) -> None:
        await wait_until(lambda: len(self.card.requests) == count)

    async def result(self, call_id: str) -> tuple[Mapping[str, Any], bool]:
        await wait_until(lambda: call_id in self.results)
        return self.results[call_id]

    def events(self) -> list[str]:
        return [e["event"] for e in entries(self.log.path)]


def make(tmp_path: Path, *, timeout_s: float = 5.0, log: Path | None = None) -> Desk:
    card, warnings = RecordingCard(), list[str]()
    act = ScriptedTool("act", Capability.EXECUTE, untrusted=False)
    registry = ToolRegistry()
    for tool in (act, ScriptedTool("look"), ScriptedTool("note", Capability.NOTES)):
        registry.register(tool)
    audit = AuditLog(log or tmp_path / "log" / "audit.jsonl")
    confirmer = Confirmer(card, timeout_s=timeout_s)
    gate = Gate(Policy(tmp_path), confirmer=confirmer, audit=audit, warn=warnings.append)

    async def send(_: int, call_id: str, name: str, result: Mapping[str, Any], how: Reply) -> bool:
        if how is Reply.INTERIM:
            desk.told.append(call_id)
            return True
        desk.results[call_id] = (result, how is Reply.SILENT)
        return True

    desk = Desk(ToolDispatcher(registry, gate, send), gate, audit, card, act, warnings)
    return desk


@pytest.fixture
def desk(tmp_path: Path) -> Desk:
    return make(tmp_path)


async def test_nothing_runs_before_the_key(desk: Desk) -> None:
    desk.call("c1", target="tests")
    await desk.shown()
    await asyncio.sleep(0.02)
    assert desk.act.runs == []
    assert desk.told == ["c1"]
    assert desk.card.requests[0].shown == 'act {"target": "tests"}'  # the arguments, no summary

    desk.gate.press(approve=True, at=LATER)
    assert await desk.result("c1") == ({"output": "ok"}, False)
    assert desk.act.runs == [{"target": "tests"}]
    assert desk.events() == ["approved", "done"]
    assert verify(desk.log.path).problems == []


async def test_a_refusal_and_silence_both_mean_no(tmp_path: Path) -> None:
    desk = make(tmp_path, timeout_s=0.05)
    desk.call("c1")
    await desk.shown()
    desk.gate.press(approve=False, at=LATER)
    assert "refused it with the key" in (await desk.result("c1"))[0]["error"]
    desk.call("c2")
    assert "did not press the approval key" in (await desk.result("c2"))[0]["error"]
    assert desk.act.runs == []
    assert desk.events() == ["denied", "timed out"]


async def test_the_approval_is_on_disk_before_the_action(desk: Desk) -> None:
    seen: list[list[str]] = []
    real = desk.act.run

    async def run(args: Mapping[str, Any]) -> Any:
        seen.append(desk.events())
        return await real(args)

    desk.act.run = run  # type: ignore[method-assign]
    desk.call("c1")
    await desk.shown()
    desk.gate.press(approve=True, at=LATER)
    await desk.result("c1")
    assert seen == [["approved"]]


async def test_what_cannot_be_logged_is_not_done_but_reading_goes_on(tmp_path: Path) -> None:
    desk = make(tmp_path, log=tmp_path)  # a folder
    desk.call("c1")
    await desk.shown()
    desk.gate.press(approve=True, at=LATER)
    assert "cannot write its log" in (await desk.result("c1"))[0]["error"]
    assert desk.act.runs == []

    desk.call("c2", "look")
    assert "output" in (await desk.result("c2"))[0]
    assert len(desk.warnings) == 1  # said once


async def test_speech_neither_approves_nor_withdraws(desk: Desk) -> None:
    desk.call("c1")
    await desk.shown()
    assert desk.dispatcher.abandon_unasked() == 0  # "yes, go ahead"
    await asyncio.sleep(0.02)
    assert desk.act.runs == []
    assert desk.card.verdicts == []

    desk.call("c2")  # the model takes the yes for a new request
    assert await desk.result("c2") == (WAITING, False)
    assert len(desk.card.requests) == 1

    desk.gate.press(approve=True, at=LATER)
    assert (await desk.result("c1"))[0] == {"output": "ok"}


async def test_what_is_running_already_is_not_asked_for_twice(desk: Desk) -> None:
    done, real = asyncio.Event(), desk.act.run

    async def run(args: Mapping[str, Any]) -> Any:
        await done.wait()
        return await real(args)

    desk.act.run = run  # type: ignore[method-assign]
    desk.call("c1")
    await desk.shown()
    desk.gate.press(approve=True, at=LATER)
    await wait_until(lambda: desk.events() == ["approved"])
    desk.call("c2")
    assert await desk.result("c2") == (RUNNING, False)
    done.set()
    assert (await desk.result("c1"))[0] == {"output": "ok"}
    assert len(desk.card.requests) == 1


async def test_what_the_user_asks_for_next_replaces_it(desk: Desk) -> None:
    desk.call("c1", target="old")
    await desk.shown()
    desk.dispatcher.abandon_unasked()  # "no, the other one"
    desk.call("c2", target="new")
    await desk.shown(2)

    assert await desk.result("c1") == (CANCELLED, True)
    desk.gate.press(approve=True, at=LATER)
    await desk.result("c2")
    assert desk.act.runs == [{"target": "new"}]


async def test_two_in_one_turn_are_asked_one_after_the_other(desk: Desk) -> None:
    desk.call("c1", target="a")
    desk.call("c2", target="b")
    await desk.shown()
    await asyncio.sleep(0.01)
    assert desk.told == ["c1"]  # the second is not on the screen yet
    desk.gate.press(approve=False, at=LATER)
    await desk.shown(2)
    desk.gate.press(approve=True, at=LATER)
    await desk.result("c2")
    assert desk.act.runs == [{"target": "b"}]


async def test_an_approved_action_is_not_stopped_by_a_thank_you(desk: Desk) -> None:
    desk.act.delay_s = 0.05
    desk.call("c1")
    await desk.shown()
    desk.gate.press(approve=True, at=LATER)
    await wait_until(lambda: desk.act.runs != [])
    desk.dispatcher.abandon_unasked()
    assert await desk.result("c1") == ({"output": "ok"}, False)


async def test_the_talk_key_withdraws_and_a_late_press_is_logged(desk: Desk) -> None:
    desk.call("c1")
    await desk.shown()
    assert desk.dispatcher.abandon_all() == 1
    assert await desk.result("c1") == (CANCELLED, True)
    assert desk.card.verdicts == [Verdict.WITHDRAWN]

    desk.gate.press(approve=True, at=LATER)
    assert desk.act.runs == []
    assert desk.events() == ["withdrawn", "late press"]
    assert "Nothing is waiting" in desk.warnings[0]


async def test_quitting_withdraws(desk: Desk) -> None:
    desk.call("c1")
    await desk.shown()
    await desk.dispatcher.aclose()
    assert desk.events() == ["withdrawn"]
    assert desk.act.runs == []


async def test_a_request_after_reading_files_says_so(desk: Desk) -> None:
    desk.call("c1", "look")
    await desk.result("c1")
    desk.call("c2")
    await desk.shown()
    assert desk.card.requests[0].after_reading

    desk.dispatcher.abandon_unasked()  # the user spoke since
    desk.call("c3", target="x")
    await desk.shown(2)
    assert not desk.card.requests[1].after_reading


async def test_a_call_that_makes_no_sense_never_reaches_the_user(desk: Desk) -> None:
    def preview(args: Mapping[str, Any]) -> str:
        raise ToolError("no such target")

    desk.act.preview = preview  # type: ignore[attr-defined]
    desk.call("c1")
    assert (await desk.result("c1"))[0] == {"error": "no such target"}
    assert desk.card.requests == []
    assert desk.events() == ["refused"]


async def test_the_log_keeps_no_secrets_no_notes_and_no_novels(desk: Desk) -> None:
    key = "AIza" + "x" * 35
    desk.call("c1", "look", path=key, text="y" * 5_000)
    desk.call("c2", "note", note="Allergic to peanuts.")
    await desk.result("c1")
    await desk.result("c2")

    text = desk.log.path.read_text(encoding="utf-8")
    assert key not in text
    assert "peanuts" not in text
    assert "(20 characters)" in text
    assert "5000 characters, sha256" in text


async def test_a_failure_is_logged_as_one(desk: Desk) -> None:
    desk.act.raises = ToolError("no")
    desk.call("c1")
    await desk.shown()
    desk.gate.press(approve=True, at=LATER)
    await desk.result("c1")
    assert desk.events() == ["approved", "failed"]
