"""An open request for the approval key, while the conversation goes on around it (ADR-0027)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from helpers import RecordingCard, wait_until
from jarvis.audit import AuditLog
from jarvis.confirm import Confirmer, Verdict
from jarvis.gate import Gate
from jarvis.policy import Policy
from jarvis.session.events import LinkState
from jarvis.session.ports import State
from jarvis.tools.base import Capability
from jarvis.voice.base import AudioOut, ToolCall, TurnComplete
from session_rig import Rig, make_rig

LATER = 1e12


@dataclass
class Asked:
    rig: Rig
    gate: Gate
    card: RecordingCard


@pytest.fixture
async def asked(tmp_path: Path) -> AsyncIterator[Asked]:
    """The user asked for something, and Jarvis has said that it needs the key."""
    card = RecordingCard()
    log = AuditLog(tmp_path / "audit.jsonl")
    gate = Gate(Policy(tmp_path), confirmer=Confirmer(card), audit=log)
    rig = await make_rig(tmp_path, gate)
    rig.tool.capability = Capability.NETWORK
    rig.session.voice_onset()
    await rig.session.send_audio(b"\x05\x00")
    await rig.session.end_turn()
    rig.fake.emit(ToolCall("c1", "probe"), TurnComplete())
    await wait_until(lambda: len(rig.results()) == 1)
    rig.fake.emit(AudioOut(b"\x01\x00"), TurnComplete())
    await rig.hear_out()
    yield Asked(rig, gate, card)
    await rig.session.close()


async def test_the_model_is_told_that_it_waits_and_then_the_outcome(asked: Asked) -> None:
    rig = asked.rig
    assert rig.results()[0]["interim"] is True
    assert rig.session.state is State.THINKING
    assert rig.session.busy  # the microphone stays open and the connection stays up

    asked.gate.press(approve=True, at=LATER)
    await wait_until(lambda: len(rig.results()) == 2)
    assert "interim" not in rig.results()[1]
    assert len(rig.tool.runs) == 1


async def test_saying_yes_keeps_the_request_and_does_not_approve_it(asked: Asked) -> None:
    session = asked.rig.session
    session.voice_onset()
    session.confirm_barge_in()
    session.finish_barge_in(b"\x06\x00")
    await wait_until(lambda: "turn" in asked.rig.fake.sent_kinds())
    asked.rig.fake.emit(AudioOut(b"\x01\x00"), TurnComplete())  # "please press the key"
    await asked.rig.hear_out()

    assert asked.card.verdicts == []
    assert asked.rig.tool.runs == []
    asked.gate.press(approve=True, at=LATER)
    await wait_until(lambda: len(asked.rig.tool.runs) == 1)


async def test_the_talk_key_withdraws_it(asked: Asked) -> None:
    asked.rig.session.begin_turn()
    await wait_until(lambda: asked.card.verdicts == [Verdict.WITHDRAWN])
    asked.gate.press(approve=True, at=LATER)
    assert asked.rig.tool.runs == []


async def test_a_lost_connection_withdraws_it_even_while_the_user_talks(asked: Asked) -> None:
    session = asked.rig.session
    session.voice_onset()
    session.confirm_barge_in()
    assert session.state is State.LISTENING

    asked.rig.fake.drop_connection()
    await wait_until(lambda: asked.card.verdicts == [Verdict.WITHDRAWN])
    await wait_until(lambda: session.link.state is LinkState.READY)
    asked.gate.press(approve=True, at=LATER)
    assert asked.rig.tool.runs == []
