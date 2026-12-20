"""Only the user's speech may leave the machine, and all of it must (ADR-0019)."""

from __future__ import annotations

from aura.audio.ears import Ears
from aura.audio.echo import MIC_FRAME_BYTES, Cleaner, Trusting
from aura.audio.vad import WINDOW_BYTES


class Turns:
    def __init__(self) -> None:
        self.log: list[str] = []
        self.audio = bytearray()

    def voice_onset(self) -> bool:
        self.log.append("onset")
        return True

    async def send_audio(self, pcm: bytes) -> None:
        self.audio += pcm

    async def end_turn(self) -> None:
        self.log.append("end")


class LoudnessModel:
    """Scores a window by its first sample, so tests decide what is speech."""

    def __init__(self) -> None:
        self.resets = 0

    def probability(self, window: bytes) -> float:
        return window[0] / 100

    def reset(self) -> None:
        self.resets += 1


class Gate:
    """A cleaner that can stop listening, like half-duplex."""

    def __init__(self) -> None:
        self.listening = True

    def clean(self, frame: bytes) -> bytes | None:
        return frame if self.listening else None


def make(cleaner: Cleaner | None = None) -> tuple[Ears, Turns]:
    turns = Turns()
    return Ears(turns, cleaner or Trusting(), LoudnessModel()), turns


async def hear(ears: Ears, level: int, windows: int) -> None:
    """`windows` whole windows at one level, delivered in 10 ms frames."""
    pcm = bytes([level]) * (WINDOW_BYTES * windows)
    for i in range(0, len(pcm), MIC_FRAME_BYTES):
        await ears.hear(pcm[i : i + MIC_FRAME_BYTES])


async def test_silence_is_never_sent() -> None:
    ears, turns = make()
    await hear(ears, 1, 100)

    assert turns.log == []
    assert turns.audio == b""


async def test_an_utterance_is_sent_with_the_moments_before_it() -> None:
    ears, turns = make()
    await hear(ears, 1, 20)
    await hear(ears, 90, 10)
    assert ears.talking
    await hear(ears, 1, 12)

    assert turns.log == ["onset", "end"]
    assert not ears.talking
    # 9 windows of pre-roll include the 3 that proved it was speech; then 7 more, then 12 silent.
    assert len(turns.audio) == WINDOW_BYTES * (9 + 7 + 12)
    assert turns.audio.count(90) == WINDOW_BYTES * 10  # every spoken sample, once
    assert turns.audio[:1] == b"\x01"


async def test_the_next_utterance_starts_clean() -> None:
    ears, turns = make()
    await hear(ears, 90, 5)
    await hear(ears, 1, 12)
    turns.audio.clear()
    await hear(ears, 1, 30)
    assert turns.audio == b""

    await hear(ears, 80, 3)
    assert turns.log == ["onset", "end", "onset"]
    assert turns.audio.count(80) == WINDOW_BYTES * 3


async def test_finishing_by_hand_ends_the_turn_once() -> None:
    ears, turns = make()
    await hear(ears, 90, 5)
    await ears.finish()
    await ears.finish()
    await hear(ears, 1, 20)

    assert turns.log == ["onset", "end"]


async def test_finishing_without_speech_sends_nothing() -> None:
    ears, turns = make()
    await hear(ears, 1, 5)
    await ears.finish()

    assert turns.log == []


async def test_half_duplex_ends_the_turn_and_hears_nothing_until_aura_stops() -> None:
    gate = Gate()
    ears, turns = make(gate)
    await hear(ears, 90, 5)
    gate.listening = False
    await hear(ears, 90, 20)
    assert turns.log == ["onset", "end"]

    gate.listening = True
    await hear(ears, 90, 3)
    assert turns.log == ["onset", "end", "onset"]
