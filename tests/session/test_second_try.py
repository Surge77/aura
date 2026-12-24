"""A turn the server made nothing of is sent once more, whole (ADR-0026)."""

from __future__ import annotations

import asyncio

import pytest

from helpers import wait_until
from jarvis.session.ports import State
from jarvis.session.second_try import CALLED, MAX_APOLOGIES, NOTE
from jarvis.voice.base import (
    AudioOut,
    HeardText,
    SaidText,
    ToolCall,
    TurnComplete,
    Usage,
    VoiceEvent,
)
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


async def test_the_wake_word_is_never_taken_for_the_room(rig: Rig) -> None:
    for n in range(MAX_APOLOGIES):
        await say(rig)
        await wait_until(lambda n=n: len(again(rig)) == n + 1)
        rig.fake.emit(*SORRY)
        await asyncio.sleep(WAIT_S)

    rig.session.begin_turn()
    rig.session.second_try.called()
    await say(rig)
    await wait_until(lambda: len(again(rig)) == MAX_APOLOGIES + 1)
    assert [note for _, note in again(rig)] == [NOTE] * MAX_APOLOGIES + [CALLED]


async def test_only_the_first_turn_begins_with_the_wake_word(rig: Rig) -> None:
    rig.session.second_try.called()
    await say(rig)
    rig.fake.emit(HeardText("Hey Jarvis"), AudioOut(b"\x01\x00"), TurnComplete())
    await asyncio.sleep(WAIT_S)
    await say(rig)
    await wait_until(lambda: again(rig) != [])
    assert again(rig)[0][1] == NOTE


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
    rig.session.budget.limited = True  # the service has refused before
    rig.fake.emit(Usage(prompt_tokens=40_000, response_tokens=1_000))
    await wait_until(lambda: rig.session.budget.meter.used() > 0)
    rig.session.budget.meter.record(20_000)
    await wait_until(lambda: rig.observer.notices != [])
    assert again(rig) == []


@pytest.mark.parametrize("sign", [HeardText("what"), AudioOut(b"\x01\x00"), ToolCall("c", "probe")])
async def test_an_answer_that_overtakes_the_end_of_the_turn_counts(
    rig: Rig, sign: VoiceEvent, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = rig.fake.end_turn

    async def slow_end_turn() -> None:
        await real()
        rig.fake.emit(sign)
        await asyncio.sleep(0.02)

    monkeypatch.setattr(rig.fake, "end_turn", slow_end_turn)
    await say(rig)
    await asyncio.sleep(3 * WAIT_S)
    assert again(rig) == []


async def test_the_rest_of_an_old_answer_is_not_a_sign(rig: Rig) -> None:
    rig.fake.emit(AudioOut(b"\x01\x00"))
    await wait_until(lambda: rig.speaker.playing)
    rig.session.begin_turn()  # the talk key cuts it off
    await rig.session.send_audio(b"\x05\x00")
    await rig.session.end_turn()
    rig.fake.emit(AudioOut(b"\x02\x00"), SaidText("and so on"))  # the server streams on
    await wait_until(lambda: len(again(rig)) == 1)


async def test_closing_does_not_leave_a_send_behind(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    ended: list[str] = []

    async def stuck(pcm: bytes, note: str) -> None:
        ended.append("started")
        try:
            await asyncio.sleep(30)
        finally:
            ended.append("cancelled")

    monkeypatch.setattr(rig.fake, "send_turn", stuck)
    await say(rig)
    await wait_until(lambda: ended == ["started"])
    rig.fake.emit(AudioOut(b"\x01\x00"))  # an answer does not cut it short
    await wait_until(lambda: rig.speaker.playing)
    assert ended == ["started"]
    await rig.session.close()
    assert ended == ["started", "cancelled"]


@pytest.mark.parametrize(
    ("said", "apologies"),
    [
        ("I'm sorry, I didn\u2019t catch that.", True),
        ("Sorry, I did not quite catch that.", True),
        ("Use an except clause to catch that error.", False),
    ],
)
async def test_only_apologies_count_as_apologies(rig: Rig, said: str, apologies: bool) -> None:
    for n in range(MAX_APOLOGIES):
        await say(rig)
        await wait_until(lambda n=n: len(again(rig)) == n + 1)
        rig.fake.emit(SaidText(said), AudioOut(b"\x01\x00"), TurnComplete())
        await rig.hear_out()
    await say(rig)
    await asyncio.sleep(3 * WAIT_S)
    assert len(again(rig)) == MAX_APOLOGIES + (0 if apologies else 1)
