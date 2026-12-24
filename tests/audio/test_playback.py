"""Playback runs on the audio thread's clock, so a hand-driven clock makes it exact."""

from __future__ import annotations

import numpy as np
import pytest

from jarvis.audio.playback import DUCKED_GAIN, Playback

BLOCK = 240  # 10 ms at 24 kHz


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class Rig:
    def __init__(self) -> None:
        self.clock = Clock()
        self.drains = 0
        self.playback = Playback(on_drained=self._drained, clock=self.clock)
        self.playback.connect(latency_s=0.02)

    def _drained(self) -> None:
        self.drains += 1

    def render(self) -> np.ndarray:
        """One block, after which 10 ms pass."""
        block = np.frombuffer(self.playback.render(BLOCK), dtype=np.int16)
        self.clock.now += 0.01
        return block


def tone(blocks: float, level: int = 10_000) -> bytes:
    return np.full(round(BLOCK * blocks), level, dtype=np.int16).tobytes()


@pytest.fixture
def rig() -> Rig:
    return Rig()


def test_silence_when_nothing_is_queued(rig: Rig) -> None:
    assert not rig.render().any()
    assert not rig.playback.playing


def test_speech_comes_out_in_order_and_is_padded_with_silence(rig: Rig) -> None:
    rig.playback.play(tone(1, 1))
    rig.playback.play(tone(0.5, 2))

    assert (rig.render() == 1).all()
    last = rig.render()
    assert (last[: BLOCK // 2] == 2).all()
    assert not last[BLOCK // 2 :].any()


def test_it_is_playing_until_the_sound_has_left_the_device(rig: Rig) -> None:
    rig.playback.play(tone(1))
    rig.render()  # handed over, but 20 ms of latency plus the block itself are still to come
    assert rig.playback.playing
    rig.render()
    rig.render()
    assert rig.drains == 0

    rig.render()
    assert not rig.playback.playing
    assert rig.drains == 1

    rig.render()
    assert rig.drains == 1  # once per stretch of speech


def test_flush_silences_the_next_block(rig: Rig) -> None:
    rig.playback.play(tone(100))
    rig.render()

    rig.playback.flush()

    assert not rig.playback.playing
    assert not rig.render().any()
    assert rig.drains == 0  # flushed, not finished


def test_ducking_ramps_within_one_block_and_holds(rig: Rig) -> None:
    rig.playback.play(tone(4))
    rig.playback.duck()

    ramp = rig.render()
    assert ramp[0] == 10_000
    assert ramp[-1] == pytest.approx(10_000 * DUCKED_GAIN, abs=1)
    assert (np.diff(ramp.astype(int)) <= 0).all()  # no click
    assert rig.render()[0] == pytest.approx(10_000 * DUCKED_GAIN, abs=1)

    rig.playback.unduck()
    rig.render()
    assert (rig.render() == 10_000).all()


def test_the_canceller_sees_exactly_what_was_played(rig: Rig) -> None:
    rig.playback.play(tone(2))
    rig.playback.duck()
    blocks = [rig.render().tobytes() for _ in range(3)]

    assert rig.playback.take_played() == blocks  # ducked level, and the silence after it
    assert rig.playback.take_played() == []


def test_flushed_speech_still_counts_as_heard_for_a_moment(rig: Rig) -> None:
    rig.playback.play(tone(10))
    rig.render()
    rig.playback.flush()

    assert rig.playback.heard_within(0.25)
    rig.clock.now += 0.3
    assert not rig.playback.heard_within(0.25)


def test_without_a_device_speech_is_dropped_not_saved_for_later(rig: Rig) -> None:
    rig.playback.play(tone(5))
    rig.playback.disconnect()
    rig.playback.play(tone(5))
    assert not rig.playback.playing

    rig.playback.connect(latency_s=0.02)
    assert not rig.render().any()
