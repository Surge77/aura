"""Whole turns through the session: states, tools, barge-in and the quota, against the fake."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from aura.policy import Policy
from aura.session.dispatch import CANCELLED
from aura.session.events import LinkSettings, LinkState
from aura.session.orchestrator import Session, SessionSettings, State
from aura.tools.base import ToolRegistry
from aura.voice.base import (
    AudioOut,
    HeardText,
    Interrupted,
    SaidText,
    ToolCall,
    TurnComplete,
    Usage,
)
from aura.voice.fake import FakeBackend
from helpers import RecordingObserver, RecordingSpeaker, ScriptedTool, wait_until

LINK = LinkSettings(backoff_s=(0.01,), poll_s=0.005)


@dataclass
class Rig:
    session: Session
    fake: FakeBackend
    speaker: RecordingSpeaker
    observer: RecordingObserver
    tool: ScriptedTool

    def results(self) -> list[dict[str, object]]:
        return [s.payload for s in self.fake.sent if s.kind == "tool_result"]


async def make_rig(tmp_path: Path, **settings: float) -> Rig:
    fake, speaker, observer = FakeBackend(), RecordingSpeaker(), RecordingObserver()
    tool = ScriptedTool()
    registry = ToolRegistry()
    registry.register(tool)
    session = Session(
        fake,
        registry,
        Policy(tmp_path),
        speaker,
        observer=observer,
        settings=SessionSettings(**settings),  # type: ignore[arg-type]
        link_settings=LINK,
    )
    await session.start()
    await wait_until(lambda: session.link.state is LinkState.READY)
    return Rig(session, fake, speaker, observer, tool)


@pytest.fixture
async def rig(tmp_path: Path) -> AsyncIterator[Rig]:
    started = await make_rig(tmp_path)
    yield started
    await started.session.close()


async def test_a_text_turn_goes_through_every_state(rig: Rig) -> None:
    assert await rig.session.ask("hello")
    rig.fake.emit(AudioOut(b"\x01\x00"), SaidText("Hi."), TurnComplete())
    await wait_until(lambda: rig.session.state is State.IDLE)

    assert rig.fake.sent_kinds() == ["text"]
    assert rig.observer.states == [State.LISTENING, State.THINKING, State.SPEAKING, State.IDLE]
    assert rig.speaker.played == [b"\x01\x00"]
    assert rig.observer.captions == [("aura", "Hi.")]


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


async def test_interrupted_flushes_and_abandons_pending_tools(rig: Rig) -> None:
    rig.tool.delay_s = 5
    await rig.session.ask("check and tell me")
    rig.fake.emit(ToolCall("c1", "probe"), AudioOut(b"\x01\x00"))
    await wait_until(lambda: rig.session.state is State.SPEAKING and rig.tool.runs != [])

    rig.fake.emit(Interrupted())
    await wait_until(lambda: rig.results() != [])

    assert rig.session.state is State.LISTENING
    assert "flush" in rig.speaker.calls
    assert rig.results()[0]["silent"] is True
    assert rig.results()[0]["result"] == CANCELLED


async def test_a_cough_only_ducks_for_a_moment(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path, duck_hold_s=0.03)
    await rig.session.ask("talk")
    rig.fake.emit(AudioOut(b"\x01\x00"))
    await wait_until(lambda: rig.speaker.playing)

    rig.session.voice_onset()
    assert rig.speaker.ducked
    await wait_until(lambda: not rig.speaker.ducked)

    assert "flush" not in rig.speaker.calls
    assert rig.session.state is State.SPEAKING
    await rig.session.close()


async def test_heard_words_while_ducked_hand_over_the_floor(rig: Rig) -> None:
    await rig.session.ask("talk")
    rig.fake.emit(AudioOut(b"\x01\x00"))
    await wait_until(lambda: rig.speaker.playing)

    rig.session.voice_onset()
    rig.fake.emit(HeardText("wait"))
    await wait_until(lambda: rig.session.state is State.LISTENING)

    assert rig.speaker.calls[-2:] == ["flush", "unduck"]


async def test_speaking_while_aura_is_silent_starts_a_new_turn(rig: Rig) -> None:
    rig.tool.delay_s = 5
    await rig.session.ask("run it")
    rig.fake.emit(ToolCall("c1", "probe"), TurnComplete())
    await wait_until(lambda: rig.tool.runs != [])

    rig.session.voice_onset()  # nothing is playing: this is the user's next turn
    await wait_until(lambda: rig.results() != [])

    assert rig.session.state is State.LISTENING
    assert rig.results()[0]["silent"] is True


async def test_the_talk_key_cuts_off_the_rest_of_the_answer(rig: Rig) -> None:
    await rig.session.ask("long answer")
    rig.fake.emit(AudioOut(b"\x01\x00"))
    await wait_until(lambda: rig.speaker.playing)

    rig.session.begin_turn()
    rig.fake.emit(AudioOut(b"\x02\x00"), TurnComplete(), AudioOut(b"\x03\x00"))
    await wait_until(lambda: len(rig.speaker.played) == 2)

    assert rig.speaker.played == [b"\x01\x00", b"\x03\x00"]  # the old turn's tail never plays


async def test_hot_quota_tightens_compression_and_recycles(rig: Rig) -> None:
    rig.fake.emit(Usage(prompt_tokens=50_000, response_tokens=3_000))  # > 80% of 65k
    await wait_until(lambda: len(rig.fake.connects) == 2)

    assert rig.fake.compression_triggers == [12_000]


async def test_an_exhausted_quota_refuses_the_turn(rig: Rig) -> None:
    rig.fake.emit(Usage(prompt_tokens=40_000, response_tokens=1_000))
    await wait_until(lambda: rig.session.quota.used() > 0)
    rig.session.quota.record(20_000)  # 61k used; the next prompt alone is 40k

    assert not await rig.session.ask("one more")
    assert "ready again in" in rig.observer.notices[-1]
    assert "text" not in rig.fake.sent_kinds()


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
