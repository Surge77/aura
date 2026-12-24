"""Who is talking, judged by level alone (ADR-0023)."""

from __future__ import annotations

import pytest

from jarvis.audio.loudness import SILENCE_DB, Loudness, level_db


def turn(loudness: Loudness, level: float, windows: int = 20) -> None:
    for i in range(windows):
        assert loudness.passes(level, speech=True, talking=i >= 3)
    loudness.turn_over()
    loudness.reset()


def says(loudness: Loudness, level: float, windows: int = 8) -> bool:
    loudness.reset()
    for i in range(windows):
        loudness.passes(level, speech=True, talking=i >= 3)
    return loudness.like_user()


def test_anyone_may_be_the_user_until_a_turn_was_understood() -> None:
    loudness = Loudness()
    assert says(loudness, 20)
    turn(loudness, 60)
    assert loudness.user_db is None

    loudness.understood()
    assert loudness.user_db == 60
    assert says(loudness, 50)
    assert not says(loudness, 49)


def test_one_understood_turn_teaches_once() -> None:
    loudness = Loudness()
    turn(loudness, 60)
    loudness.understood()
    turn(loudness, 40, windows=11)  # "yes": too short to say much about the speaker
    loudness.understood()

    assert loudness.user_db == 60


def test_the_user_is_the_median_of_the_latest_turns() -> None:
    loudness = Loudness()
    for level in (30, 60, 62, 61, 80, 59):  # 30 is forgotten, 80 was somebody else
        turn(loudness, level)
        loudness.understood()

    assert loudness.user_db == 61


def test_soft_sounds_between_loud_ones_belong_to_the_same_voice() -> None:
    loudness = Loudness()
    levels = [60.0, 60.0, 60.0, 30.0, 30.0, 30.0, 30.0, 60.0]
    assert all(loudness.passes(v, speech=True, talking=True) for v in levels)

    assert [loudness.passes(30, speech=True, talking=True) for _ in range(6)] == [True] * 4 + [
        False
    ] * 2


def test_a_blip_before_an_utterance_does_not_count_towards_it() -> None:
    loudness = Loudness()
    loudness.passes(90, speech=True, talking=False)  # a door
    for _ in range(5):
        loudness.passes(20, speech=False, talking=False)

    assert loudness.passes(50, speech=True, talking=True)


def test_level_of_a_window() -> None:
    assert level_db(b"\0\0" * 512) == SILENCE_DB
    assert level_db((1000).to_bytes(2, "little") * 512) == pytest.approx(60)
