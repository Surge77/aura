from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from fake_pc import FakePc
from gate_rig import LATER, make
from helpers import ScriptedTool, wait_until
from jarvis.audit import AuditLog, entries
from jarvis.look import Eye
from jarvis.pc import PcError
from jarvis.session.answer import Answer
from jarvis.tools.base import Capability, ToolError
from jarvis.tools.look import LookAtScreen
from jarvis.voice.base import AudioOut, Picture, Reply, ToolCall, TurnComplete
from jarvis.voice.fake import FakeBackend
from session_rig import make_rig

PICTURE = Picture(b"jpeg", "[the screen]")


def looking(pc: FakePc, tmp_path: Path) -> tuple[LookAtScreen, list[str], AuditLog]:
    told, log = list[str](), AuditLog(tmp_path / "log" / "audit.jsonl")
    return LookAtScreen(Eye(pc, log, told.append)), told, log


async def test_the_user_and_the_log_know_of_every_look(tmp_path: Path) -> None:
    tool, told, log = looking(FakePc(tmp_path), tmp_path)
    result = await tool.run({})
    assert result.picture is not None
    assert "because you called look_at_screen" in result.picture.note
    assert told == ["Jarvis looked at the screen, with Visual Studio Code in front."]
    assert [line["event"] for line in entries(log.path)] == ["screenshot"]


async def test_a_repeated_call_sends_no_second_picture(tmp_path: Path) -> None:
    pc = FakePc(tmp_path)
    tool, _, _ = looking(pc, tmp_path)
    await tool.run({})
    assert (await tool.run({})).picture is None
    assert pc.did == ["screenshot"]


async def test_a_window_that_names_a_secret_file_is_not_shown(tmp_path: Path) -> None:
    pc = FakePc(tmp_path, title=".env - shop - Visual Studio Code")
    tool, told, log = looking(pc, tmp_path)
    with pytest.raises(ToolError, match=r"\.env may hold secrets"):
        await tool.run({})
    assert told == [] and not log.path.exists()
    pc.title = "basket.py"  # closed since: it may look again at once
    assert (await tool.run({})).picture is not None


async def test_no_picture_that_cannot_be_logged(tmp_path: Path) -> None:
    (tmp_path / "log").write_text("a file where the folder should be")
    tool, _, _ = looking(FakePc(tmp_path), tmp_path)
    with pytest.raises(ToolError, match="Cannot write the log"):
        await tool.run({})
    tool, _, _ = looking(FakePc(tmp_path, error=PcError("No window is in front.")), tmp_path)
    with pytest.raises(ToolError, match="No window is in front"):
        await tool.run({})


async def test_it_needs_the_key(tmp_path: Path) -> None:
    pc = FakePc(tmp_path)
    tool, _, _ = looking(pc, tmp_path)
    desk = make(tmp_path, tool)
    desk.dispatcher.submit(ToolCall("a", "look_at_screen"), 1)
    desk.dispatcher.turn_over()
    await desk.shown()
    assert pc.did == []
    desk.gate.press(approve=True, at=LATER)
    await desk.result("a")
    assert pc.did == ["screenshot"]


async def test_the_picture_is_what_the_model_answers() -> None:
    """Inside a result it is too blurred to read, and before the result it is not seen at all."""
    backend = FakeBackend()
    await backend.connect()
    answer = Answer("a", "look_at_screen", {"output": "next"}, Reply.FINAL, PICTURE)
    await answer.send_to(backend)
    assert backend.sent_kinds() == ["tool_result", "picture turn"]
    assert backend.sent[0].payload["silent"] and not answer.silent


async def test_a_look_in_a_conversation(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    rig.tool.picture = PICTURE
    await rig.session.ask("what is on my screen?")
    rig.fake.emit(ToolCall("a", "probe"), TurnComplete())
    await wait_until(lambda: "picture turn" in rig.fake.sent_kinds())
    assert rig.session.busy  # the answer is still to come: no reconnect now
    rig.fake.emit(AudioOut(b"\0\0"), TurnComplete())
    await rig.hear_out()
    assert not rig.session.busy
    await rig.session.close()


async def test_a_picture_waits_for_the_other_calls_of_its_turn(tmp_path: Path) -> None:
    look = ScriptedTool("screen", untrusted=False, picture=PICTURE)
    slow = ScriptedTool("slow", delay_s=0.05)
    desk = make(tmp_path, look, slow)
    for call_id, name in (("a", "screen"), ("b", "slow")):
        desk.dispatcher.submit(ToolCall(call_id, name), 1)
    desk.dispatcher.turn_over()
    await desk.result("a")
    assert desk.dispatcher.sent == [("b", True), ("a", False)]


async def test_nobody_gets_the_picture_after_the_user_went_on(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    rig.tool.picture = PICTURE
    await rig.session.ask("what is on my screen?")
    rig.fake.emit(ToolCall("a", "probe"))
    await wait_until(lambda: rig.tool.runs != [])
    await asyncio.sleep(0.02)
    rig.session.hush()
    await wait_until(lambda: rig.results() != [])
    await asyncio.sleep(0.02)
    assert "picture turn" not in rig.fake.sent_kinds()
    await rig.session.close()


async def test_what_is_on_the_screen_counts_as_untrusted(tmp_path: Path) -> None:
    look = ScriptedTool("screen", untrusted=False, picture=PICTURE)
    act = ScriptedTool("app", Capability.CONTROL)
    desk = make(tmp_path, look, act)
    desk.dispatcher.submit(ToolCall("a", "screen"), 1)
    desk.dispatcher.turn_over()
    await desk.result("a")
    desk.dispatcher.submit(ToolCall("b", "app"), 1)
    await desk.shown()
    assert act.runs == []
