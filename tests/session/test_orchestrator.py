"""Whole turns through the session: states, tools and reconnects, against the fake."""

from __future__ import annotations

from pathlib import Path

import pytest

from helpers import wait_until
from jarvis.session import batch
from jarvis.session.events import LinkState
from jarvis.session.ports import State
from jarvis.voice.base import (
    AudioOut,
    HeardText,
    ResumptionHandle,
    SaidText,
    ToolCall,
    TurnComplete,
)
from session_rig import Rig, make_rig


async def test_a_text_turn_goes_through_every_state(rig: Rig) -> None:
    assert await rig.session.ask("hello")
    rig.fake.emit(AudioOut(b"\x01\x00"), SaidText("Hi."), TurnComplete())
    await rig.hear_out()

    assert rig.fake.sent_kinds() == ["text"]
    assert rig.observer.states == [State.LISTENING, State.THINKING, State.SPEAKING, State.IDLE]
    assert rig.speaker.played == [b"\x01\x00"]
    assert rig.observer.captions == [("jarvis", "Hi.")]


async def test_a_spoken_turn_ends_on_the_local_decision(rig: Rig) -> None:
    rig.session.begin_turn()
    await rig.session.send_audio(b"\x00\x00")
    await rig.session.end_turn()

    assert rig.fake.sent_kinds() == ["audio", "end_turn"]
    assert rig.session.state is State.THINKING


async def test_a_tool_call_runs_through_the_gate_and_answers(rig: Rig) -> None:
    await rig.session.ask("what is in src?")
    rig.fake.emit(ToolCall("c1", "probe", {"path": "src"}), TurnComplete())
    await wait_until(lambda: rig.results() != [])

    [result] = rig.results()
    assert result["call_id"] == "c1"
    assert result["silent"] is False
    assert rig.tool.runs == [{"path": "src"}]


async def test_turn_complete_with_a_tool_pending_keeps_thinking(rig: Rig) -> None:
    rig.tool.delay_s = 5
    await rig.session.ask("run it")
    rig.fake.emit(ToolCall("c1", "probe"), TurnComplete())
    await wait_until(lambda: rig.tool.runs != [])

    assert rig.session.state is State.THINKING


async def test_a_drop_mid_answer_resets_to_idle(rig: Rig) -> None:
    await rig.session.ask("talk")
    rig.fake.emit(AudioOut(b"\x01\x00"))
    await wait_until(lambda: rig.session.state is State.SPEAKING)

    rig.fake.drop_connection()
    await wait_until(lambda: rig.session.state is State.IDLE)
    await wait_until(lambda: rig.session.link.generation == 2)


async def test_going_offline_tells_the_user(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    rig.fake.fail_connects = 2
    rig.fake.drop_connection()
    await wait_until(lambda: rig.observer.notices != [])

    assert "Press the talk key" in rig.observer.notices[0]
    rig.session.begin_turn()  # the key revives the link
    await wait_until(lambda: rig.session.link.state is LinkState.READY)
    await rig.session.close()


async def test_user_words_are_captioned(rig: Rig) -> None:
    rig.fake.emit(HeardText("what changed?"))
    await wait_until(lambda: rig.observer.captions != [])

    assert rig.observer.captions == [("user", "what changed?")]


async def test_speaking_revives_an_offline_link_like_the_key_does(rig: Rig) -> None:
    rig.fake.fail_connects = 2
    rig.fake.drop_connection()
    await wait_until(lambda: rig.session.link.state is LinkState.OFFLINE)

    rig.session.voice_onset()
    await rig.session.send_audio(b"\x00\x00")
    await rig.session.end_turn()
    await wait_until(lambda: rig.session.link.state is LinkState.READY)

    assert rig.fake.sent_kinds() == ["audio", "end_turn"]  # nothing said meanwhile was lost


async def test_an_answer_after_a_tool_result_is_still_owed_when_its_turn_completes(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(batch, "HOLD_S", 0.01)  # the end of the turn comes later than expected
    await rig.session.ask("what is in src?")
    rig.fake.emit(ToolCall("c1", "probe"))
    await wait_until(lambda: rig.results() != [])
    rig.fake.emit(TurnComplete())
    await wait_until(lambda: not rig.session.link.generating)

    assert rig.session.state is State.THINKING
    assert rig.session.busy

    rig.fake.emit(AudioOut(b"\x01\x00"), TurnComplete())
    await rig.hear_out()
    assert rig.session.state is State.IDLE
    assert not rig.session.busy


async def test_an_answer_is_owed_when_the_tools_turn_completes_before_the_result(
    rig: Rig,
) -> None:
    rig.tool.delay_s = 0.05
    await rig.session.ask("what is in src?")
    rig.fake.emit(ToolCall("c1", "probe"), TurnComplete())
    await wait_until(lambda: rig.results() != [])
    await wait_until(lambda: rig.session.state is State.THINKING)

    assert rig.session.busy


async def test_a_hushed_tool_turn_does_not_come_back_as_thinking(rig: Rig) -> None:
    rig.tool.delay_s = 5
    await rig.session.ask("what is in src?")
    rig.fake.emit(ToolCall("c1", "probe", {}))
    await wait_until(lambda: rig.tool.runs != [])

    rig.session.hush()  # the device went away: no more frames will put the state right
    rig.fake.emit(TurnComplete(), HeardText("late"))
    await wait_until(lambda: rig.observer.captions != [])

    assert rig.session.state is State.IDLE
    assert not rig.session.busy


async def test_a_sentence_cut_off_by_a_lost_microphone_is_not_continued(rig: Rig) -> None:
    rig.fake.emit(ResumptionHandle("h1", resumable=True))
    await wait_until(lambda: rig.session.link.handle == "h1")
    rig.session.begin_turn()
    await rig.session.send_audio(b"\x00\x00")  # the server has a turn that will never end
    rig.session.hush()

    await wait_until(lambda: rig.session.link.generation == 2)
    assert rig.fake.connects == [None, "h1"]  # the same conversation, without the half sentence
    assert not rig.session.busy
