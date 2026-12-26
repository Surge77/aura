"""A voice is a level here: the first byte of what is said, in hundredths."""

from __future__ import annotations

import pytest

from ears_rig import LoudnessModel, Turns, hear
from jarvis.audio.ears import STRANGERS_S, Ears
from jarvis.audio.echo import Trusting
from jarvis.audio.vad import WINDOW_BYTES, WINDOW_S
from jarvis.audio.whose import SURE, Whose, enough
from jarvis.session.ports import Onset

QUIET, SPEECH = 0, 80


class Voice:
    """How much like the user everything sounds, until the test says otherwise."""

    def __init__(self, like: float) -> None:
        self.like = like
        self.heard: list[bytes] = []

    def __call__(self, pcm: bytes) -> float:
        self.heard.append(pcm)
        return self.like


def windows(seconds: float) -> int:
    return round(seconds / WINDOW_S)


def make(like: float, onset: Onset = Onset.TURN) -> tuple[Ears, Turns, Voice, list[str]]:
    turns, voice, told = Turns(onset), Voice(like), list[str]()
    whose = Whose(voice)
    whose.tell = told.append
    return Ears(turns, Trusting(), LoudnessModel(), whose=whose), turns, voice, told


def test_the_longer_it_is_the_more_alike_it_has_to_be() -> None:
    bars = [enough(seconds) for seconds in (0.3, 0.5, 0.8, 1.2, 2.0, 9.0)]
    assert bars == sorted(bars)
    assert bars[-1] == bars[-2] == SURE


async def test_the_user_is_heard_whole_although_it_was_held_back() -> None:
    ears, turns, _, told = make(0.9)
    await hear(ears, QUIET, 20)
    await hear(ears, SPEECH, windows(0.3))
    assert turns.log == ["onset?"]
    assert not turns.audio  # nobody knows yet whose it is
    assert ears.has_turn  # but the key ends it
    await hear(ears, SPEECH, windows(1.0))
    assert turns.log == ["onset?", "onset"]
    await hear(ears, QUIET, windows(1.0))
    assert turns.log == ["onset?", "onset", "end"]
    assert turns.audio.count(SPEECH) == (windows(0.3) + windows(1.0)) * WINDOW_BYTES
    assert not told


async def test_nothing_other_people_say_goes_out() -> None:
    ears, turns, _, told = make(0.3)
    for _ in range(2):
        await hear(ears, SPEECH, windows(3.0))
        assert ears.talking
        assert not ears.has_turn  # so a television does not keep the conversation open
        await hear(ears, QUIET, windows(1.0))
    assert turns.log == ["onset?", "dismiss"] * 2
    assert not turns.audio
    assert len(told) == 1  # once in a conversation
    assert "voice learn" in told[0]


async def test_a_short_word_has_to_be_only_a_little_alike() -> None:
    ears, turns, _, _ = make(0.35)
    await hear(ears, SPEECH, windows(0.5))
    await hear(ears, QUIET, windows(1.0))
    assert turns.log == ["onset?", "onset", "end"]


async def test_a_cough_is_not_worth_telling() -> None:
    ears, turns, _, told = make(0.0)
    await hear(ears, SPEECH, windows(0.4))
    await hear(ears, QUIET, windows(1.0))
    assert turns.log == ["onset?", "dismiss"]
    assert not told


async def test_the_user_can_join_in() -> None:
    ears, turns, voice, _ = make(0.1)
    await hear(ears, SPEECH, windows(10.0))
    voice.like = 0.9
    await hear(ears, SPEECH, windows(1.0))
    assert turns.log == ["onset?", "onset"]
    assert len(turns.audio) <= (windows(STRANGERS_S + 1.0) + 1) * WINDOW_BYTES  # not all of it


async def test_the_key_ends_a_turn_before_it_is_clear() -> None:
    ears, turns, _, _ = make(0.4)
    await hear(ears, SPEECH, windows(0.6))
    await ears.finish()
    assert turns.log == ["onset?", "onset", "end"]
    ears, turns, _, _ = make(0.1)
    await hear(ears, SPEECH, windows(0.6))
    await ears.finish()
    assert turns.log == ["onset?", "dismiss"]


async def test_only_speech_is_compared() -> None:
    ears, _, voice, _ = make(0.4)
    await hear(ears, SPEECH, windows(0.7))
    await hear(ears, QUIET, windows(1.0))
    assert voice.heard[-1].count(SPEECH) == len(voice.heard[-1])


@pytest.mark.parametrize(
    ("like", "log"),
    [(0.9, ["onset?", "confirm", "finish"]), (0.2, ["onset?", "dismiss"])],
)
async def test_only_the_user_interrupts_jarvis(like: float, log: list[str]) -> None:
    ears, turns, _, _ = make(like, Onset.OVER_JARVIS)
    await hear(ears, SPEECH, windows(2.0))
    await hear(ears, QUIET, windows(1.0))
    assert turns.log == log


async def test_a_short_stop_over_jarvis_counts_at_its_end() -> None:
    ears, turns, _, _ = make(0.35, Onset.OVER_JARVIS)
    await hear(ears, SPEECH, windows(0.5))
    assert turns.log == ["onset?"]
    await hear(ears, QUIET, windows(1.0))
    assert turns.log == ["onset?", "confirm", "finish"]


async def test_jarvis_may_have_begun_to_talk_before_it_was_clear() -> None:
    ears, turns, _, _ = make(0.9)
    await hear(ears, SPEECH, windows(0.3))
    turns.onset = Onset.OVER_JARVIS
    await hear(ears, SPEECH, windows(0.5))
    await hear(ears, QUIET, windows(1.0))
    assert turns.log == ["onset?", "onset", "confirm", "finish"]
    assert len(turns.whole) == 1


async def test_the_wake_word_has_to_be_the_users() -> None:
    ears, _, voice, told = make(0.15)
    call = [bytes([QUIET]) * 320] * 50 + [bytes([SPEECH]) * 320] * 70 + [bytes([QUIET]) * 320] * 30
    assert not await ears.called_by_user(call)
    assert "Jarvis" in told[0]
    assert len(voice.heard[0]) == 75 * 320  # without the quiet around it
    voice.like = 0.3
    assert await ears.called_by_user(call)


async def test_without_a_voice_everybody_is_the_user() -> None:
    ears = Ears(Turns(), Trusting(), LoudnessModel())
    assert await ears.called_by_user([b"\0" * 320])


async def test_the_log_can_say_how_alike_it_was() -> None:
    whose = Whose(voice := Voice(0.2))
    whose.hear([bytes([SPEECH]) * WINDOW_BYTES] * 5, speech=True)
    whose.hear([bytes([SPEECH]) * WINDOW_BYTES] * 5, speech=True)
    whose.hear([bytes([SPEECH]) * WINDOW_BYTES] * 5, speech=True)
    assert not await whose.users(over=True)
    assert whose.last is None
    voice.like = 0.654
    assert await whose.users(over=True)
    assert whose.last == 0.65
