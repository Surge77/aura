"""A turn the server made nothing of is sent once more, whole (ADR-0026)."""

from __future__ import annotations

import asyncio

import pytest

from aura.session.ports import State
from aura.session.second_try import MAX_APOLOGIES, NOTE
from aura.voice.base import AudioOut, HeardText, SaidText, ToolCall, TurnComplete, Usage, VoiceEvent
from helpers import wait_until
from session_rig import Rig

WAIT_S = 0.05
SORRY = (SaidText("I didn't "), SaidText("catch that."), AudioOut(b"\x01\x00"), TurnComplete())


@pytest.fixture(autouse=True)
def short_wait(rig: Rig) -> None:
    rig.session.link.activity._prepare_wait_s = WAIT_S  # pyright: ignore[reportPrivateUsage]


async def say(rig: Rig, pcm: bytes = b"\x05\x00") -> None:
    rig.session.voice_onset()
    await rig.session.send_audio(pcm)
    await rig.session.send_audio(pcm)
    await rig.session.end_turn()


def again(rig: Rig) -> list[tuple[bytes, str]]:
    return [s.payload for s in rig.fake.sent if s.kind == "turn"]


async def test_a_turn_with_no_sign_of_an_answer_is_sent_again_whole(rig: Rig) -> None:
    await say(rig)
    assert again(rig) == []  # not before the server had its time
    await wait_until(lambda: again(rig) != [])

    assert again(rig) == [(b"\x05\x00\x05\x00", NOTE)]
    assert rig.session.state is State.THINKING
    await asyncio.sleep(3 * WAIT_S)
    assert len(again(rig)) == 1  # one second try, not a third


@pytest.mark.parametrize("sign", [HeardText("what"), AudioOut(b"\x01\x00"), ToolCall("c", "probe")])
async def test_any_sign_of_an_answer_is_enough(rig: Rig, sign: VoiceEvent) -> None:
    await say(rig)
    rig.fake.emit(sign)
    await asyncio.sleep(3 * WAIT_S)
    assert again(rig) == []


async def test_a_transcript_before_the_turn_is_over_counts(rig: Rig) -> None:
    rig.session.voice_onset()
    await rig.session.send_audio(b"\x05\x00")
    rig.fake.emit(HeardText("what is"))
    await wait_until(lambda: rig.session.understood == 1)
    await rig.session.end_turn()
    await asyncio.sleep(3 * WAIT_S)
    assert again(rig) == []


async def test_it_waits_while_somebody_is_talking(rig: Rig) -> None:
    await say(rig)
    rig.session.voice_onset()
    await asyncio.sleep(3 * WAIT_S)
    assert again(rig) == []
    rig.session.dismiss_barge_in()  # a cough
    await wait_until(lambda: len(again(rig)) == 1)


async def test_a_new_turn_or_the_key_replaces_it(rig: Rig) -> None:
    await say(rig)
    rig.session.voice_onset()
    rig.session.confirm_barge_in()
    rig.session.finish_barge_in(b"\x06\x00")
    await wait_until(lambda: len(again(rig)) == 1)
    assert again(rig)[0][0] == b"\x06\x00"

    rig.session.hush()
    await say(rig)
    rig.session.hush()
    await asyncio.sleep(3 * WAIT_S)
    assert len(again(rig)) == 1


async def test_a_room_that_goes_on_talking_is_not_apologised_to_for_ever(rig: Rig) -> None:
    for n in range(MAX_APOLOGIES):
        await say(rig)
        await wait_until(lambda n=n: len(again(rig)) == n + 1)
        rig.fake.emit(*SORRY)
        await rig.hear_out()
    await say(rig)
    await asyncio.sleep(3 * WAIT_S)
    assert len(again(rig)) == MAX_APOLOGIES

    rig.fake.emit(HeardText("hello"), AudioOut(b"\x01\x00"), TurnComplete())  # understood again
    await rig.hear_out()
    await say(rig)
    await wait_until(lambda: len(again(rig)) == MAX_APOLOGIES + 1)


async def test_a_user_who_is_always_quiet_keeps_getting_answers(rig: Rig) -> None:
    for n in range(MAX_APOLOGIES + 2):
        await say(rig)
        await wait_until(lambda n=n: len(again(rig)) == n + 1)
        rig.fake.emit(SaidText("A tuple cannot change."), AudioOut(b"\x01\x00"), TurnComplete())
        await rig.hear_out()


async def test_an_answer_in_between_starts_the_count_again(rig: Rig) -> None:
    answer = (SaidText("A tuple cannot change."), AudioOut(b"\x01\x00"), TurnComplete())
    replies = (*[SORRY] * (MAX_APOLOGIES - 1), answer, *[SORRY] * MAX_APOLOGIES)
    for n, reply in enumerate(replies):
        await say(rig)
        await wait_until(lambda n=n: len(again(rig)) == n + 1)
        rig.fake.emit(*reply)
        await rig.hear_out()


async def test_no_second_try_beyond_the_quota(rig: Rig) -> None:
    await say(rig)
    rig.fake.emit(Usage(prompt_tokens=40_000, response_tokens=1_000))
    await wait_until(lambda: rig.session.budget.meter.used() > 0)
    rig.session.budget.meter.record(20_000)
    await wait_until(lambda: rig.observer.notices != [])
    assert again(rig) == []
