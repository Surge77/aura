"""What the talk key does at each moment, with a fake microphone and the scripted backend."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from conversation_rig import QUIET, SPEECH, Rig, open_rig, settle
from helpers import wait_until
from jarvis.session.ports import State
from jarvis.voice.base import AudioOut, TurnComplete, Usage


@pytest.fixture
async def rig(tmp_path: Path) -> AsyncIterator[Rig]:
    async with open_rig(tmp_path) as rig:
        yield rig


async def test_the_microphone_is_closed_until_the_key(rig: Rig) -> None:
    assert rig.streams.opens == 0

    await rig.press()

    assert rig.streams.live
    assert rig.session.state is State.LISTENING


async def test_a_spoken_question_is_answered_aloud(rig: Rig) -> None:
    await rig.press()
    await rig.hear(SPEECH, 0.5)
    await rig.hear(QUIET, 0.5)
    assert rig.session.state is State.THINKING
    assert rig.fake.sent_kinds()[-1] == "end_turn"

    await rig.answer()
    assert rig.session.state is State.SPEAKING
    assert rig.streams.live  # still open, so the user can interrupt or go on


async def test_the_key_while_talking_ends_the_turn_at_once(rig: Rig) -> None:
    await rig.press()
    await rig.hear(SPEECH, 0.5)
    await rig.press()

    assert rig.session.state is State.THINKING
    assert rig.fake.sent_kinds()[-1] == "end_turn"
    assert rig.streams.live


async def test_the_key_interrupts_jarvis_and_listens(rig: Rig) -> None:
    await rig.press()
    await rig.hear(SPEECH, 0.5)
    await rig.press()
    await rig.answer(finished=False)

    await rig.press()

    assert not rig.playback.playing
    assert rig.session.state is State.LISTENING
    assert rig.streams.live


async def test_the_key_interrupts_jarvis_while_somebody_else_talks(rig: Rig) -> None:
    await rig.press()
    await rig.hear(SPEECH, 0.5)
    await rig.press()
    await rig.answer(finished=False)
    await rig.hear(SPEECH, 0.2)  # over Jarvis, and not taken for the user yet
    assert rig.playback.playing

    await rig.press()

    assert not rig.playback.playing
    assert rig.session.state is State.LISTENING


async def test_the_key_with_nothing_going_on_closes_the_microphone(rig: Rig) -> None:
    await rig.press()
    await rig.press()

    assert not rig.streams.live
    assert rig.session.state is State.IDLE
    assert rig.fake.sent_kinds() == []


async def test_an_unused_microphone_closes_itself(rig: Rig) -> None:
    await rig.press()
    await rig.hear(QUIET, 19.9)
    assert rig.streams.live
    await rig.hear(QUIET, 0.2)

    assert not rig.streams.live
    assert "nobody has spoken" in rig.observer.notices[-1]


async def test_the_microphone_stays_open_while_jarvis_speaks(rig: Rig) -> None:
    await rig.press()
    await rig.hear(SPEECH, 0.5)
    await rig.press()
    await rig.answer()
    await rig.hear(QUIET, 30)

    assert rig.streams.live


async def test_noise_that_is_never_answered_does_not_think_for_ever(rig: Rig) -> None:
    await rig.press()
    await rig.hear(SPEECH, 0.2)
    await rig.hear(QUIET, 0.5)
    assert rig.session.state is State.THINKING

    await asyncio.sleep(0.1)  # answer_wait_s, and a few ticks of Windows' 16 ms clock
    await rig.hear(QUIET, 0.01)
    assert rig.session.state is State.IDLE


async def test_a_microphone_that_will_not_open_is_explained(rig: Rig) -> None:
    rig.streams.error = "could not open the headset"
    await rig.press()

    assert rig.observer.notices == ["could not open the headset"]
    assert rig.session.state is State.IDLE

    rig.streams.error = None
    await rig.press()
    assert rig.streams.live


async def test_a_lost_device_closes_the_conversation_and_drops_the_answer(rig: Rig) -> None:
    await rig.press()
    await rig.hear(SPEECH, 0.5)
    await rig.press()
    await rig.answer(finished=False)

    rig.streams.on_lost()
    await settle()
    assert not rig.streams.live
    assert "went away" in rig.observer.notices[-1]

    rig.fake.emit(AudioOut(b"\2\0" * 2400), TurnComplete())
    await settle()
    assert not rig.playback.playing
    assert rig.session.state is State.IDLE


async def test_no_microphone_when_the_quota_refuses(rig: Rig) -> None:
    rig.session.budget.limited = True  # the service has refused before
    rig.fake.emit(Usage(prompt_tokens=40_000, response_tokens=24_000))
    await wait_until(lambda: rig.session.budget.meter.used() > 0)
    await rig.press()

    assert not rig.streams.live
    assert "limit reached" in rig.observer.notices[-1]


async def test_a_stuck_loop_drops_the_oldest_frames_and_counts_them(rig: Rig) -> None:
    await rig.press()
    for _ in range(600):  # all before the loop gets a turn
        rig.streams.on_frame(QUIET)
    await settle()

    assert rig.conversation.dropped_frames == 100
