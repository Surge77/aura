"""What the model asks for in one turn it gets as one thing to answer (ADR-0033): one answer that
knows everything, not one for each result."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from gate_rig import LATER, Desk, make
from helpers import ScriptedTool, wait_until
from jarvis.session import batch
from jarvis.session.dispatch import CANCELLED
from jarvis.tools.base import Capability, ToolResult
from jarvis.voice.base import ToolCall, TurnComplete
from session_rig import make_rig


class Waits(ScriptedTool):
    """Finishes when the test says so."""

    def __init__(self, name: str, capability: Capability = Capability.READ, **kw: Any) -> None:
        super().__init__(name, capability, **kw)
        self.go = asyncio.Event()

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        await self.go.wait()
        return await super().run(args)


def submit(desk: Desk, *calls: tuple[str, str]) -> None:
    for call_id, name in calls:
        desk.dispatcher.submit(ToolCall(call_id, name), generation=1)


async def test_only_the_last_result_is_to_be_answered(tmp_path: Path) -> None:
    slow = Waits("slow")
    desk = make(tmp_path, slow)
    submit(desk, ("a", "slow"), ("b", "look"), ("c", "look"))
    desk.dispatcher.turn_over()
    await wait_until(lambda: len(desk.results) == 2)
    assert desk.dispatcher.sent == [("b", True), ("c", True)]
    slow.go.set()
    await desk.result("a")
    assert desk.dispatcher.sent[-1] == ("a", False)


async def test_a_result_waits_for_the_other_calls_of_its_turn(tmp_path: Path) -> None:
    desk = make(tmp_path)
    submit(desk, ("a", "look"))
    await asyncio.sleep(0.03)  # it has its result, but more calls may come
    assert desk.results == {}
    submit(desk, ("b", "look"))
    desk.dispatcher.turn_over()
    await wait_until(lambda: len(desk.results) == 2)
    assert [silent for _, silent in desk.dispatcher.sent] == [True, False]

    submit(desk, ("c", "look"))
    desk.dispatcher.turn_over()
    await desk.result("c")
    assert desk.dispatcher.sent[-1] == ("c", False)


async def test_the_session_says_when_the_turn_is_over(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    await rig.session.ask("what is in src?")
    rig.fake.emit(ToolCall("a", "probe"), ToolCall("b", "probe"), TurnComplete())
    await wait_until(lambda: len(rig.results()) == 2)
    assert [result["silent"] for result in rig.results()] == [True, False]
    await rig.session.close()


async def test_a_turn_whose_end_is_lost_is_answered_all_the_same(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(batch, "HOLD_S", 0.02)
    desk = make(tmp_path)
    submit(desk, ("a", "look"))
    assert (await desk.result("a"))[1] is False


async def test_nobody_waits_for_what_waits_for_the_key(tmp_path: Path) -> None:
    desk = make(tmp_path)
    submit(desk, ("key", "act"), ("a", "look"))
    desk.dispatcher.turn_over()
    assert (await desk.result("a"))[1] is False
    await desk.shown()
    desk.gate.press(approve=True, at=LATER)
    assert (await desk.result("key"))[1] is False


async def test_what_the_server_takes_back_is_not_waited_for(tmp_path: Path) -> None:
    slow = Waits("slow")
    desk = make(tmp_path, slow)
    submit(desk, ("a", "slow"), ("b", "look"))
    await asyncio.sleep(0.02)
    desk.dispatcher.withdraw(["a"])
    await wait_until(lambda: "a" not in desk.dispatcher.pending)
    desk.dispatcher.turn_over()
    assert (await desk.result("b"))[1] is False

    submit(desk, ("c", "look"))
    await asyncio.sleep(0.02)
    desk.dispatcher.withdraw(["c"])  # it has a result, which nobody wants
    desk.dispatcher.turn_over()
    await wait_until(lambda: not desk.dispatcher.pending)
    assert "c" not in desk.results


async def test_a_new_question_ends_the_wait_and_keeps_out_what_was_read(tmp_path: Path) -> None:
    """The new turn has read nothing: what comes into it now would not count as untrusted."""
    desk = make(tmp_path, ScriptedTool("status", untrusted=False, output="42 percent"))
    submit(desk, ("a", "look"), ("b", "status"))
    await asyncio.sleep(0.02)
    assert desk.results == {}
    desk.dispatcher.abandon_unasked()
    assert await desk.result("a") == (CANCELLED, True)
    assert await desk.result("b") == ({"output": "42 percent"}, True)


async def test_a_note_that_was_saved_is_not_called_cancelled(tmp_path: Path) -> None:
    desk = make(tmp_path)
    note = desk.dispatcher._registry.get("note")  # pyright: ignore[reportPrivateUsage]
    assert isinstance(note, ScriptedTool)
    note.untrusted = False
    submit(desk, ("a", "note"))
    await wait_until(lambda: note.runs != [])
    desk.dispatcher.abandon_unasked()
    result, silent = await desk.result("a")
    assert silent
    assert "output" in result


async def test_closing_does_not_wait_for_the_end_of_the_turn(tmp_path: Path) -> None:
    desk = make(tmp_path)
    submit(desk, ("a", "look"))
    await asyncio.sleep(0.02)
    async with asyncio.timeout(1):
        await desk.dispatcher.aclose()
    assert desk.results == {}
