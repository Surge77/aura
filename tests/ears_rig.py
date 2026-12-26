"""Ears that hear made-up speech: every byte of a frame says how much it sounds like it."""

from __future__ import annotations

from jarvis.audio.ears import Ears
from jarvis.audio.echo import MIC_FRAME_BYTES, Cleaner, Trusting
from jarvis.audio.vad import WINDOW_BYTES
from jarvis.session.ports import Onset


class Turns:
    def __init__(self, onset: Onset = Onset.TURN) -> None:
        self.onset = onset
        self.log: list[str] = []
        self.audio = bytearray()
        self.whole: list[bytes] = []
        self.understood = 0

    def voice_onset(self, *, sure: bool = True) -> Onset:
        self.log.append("onset" if sure else "onset?")
        return self.onset if sure or self.onset is Onset.OVER_JARVIS else Onset.UNSURE

    def confirm_barge_in(self) -> None:
        self.log.append("confirm")

    def dismiss_barge_in(self) -> None:
        self.log.append("dismiss")

    def finish_barge_in(self, pcm: bytes) -> None:
        self.log.append("finish")
        self.whole.append(pcm)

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


class EchoResidue:
    """A canceller that removed nearly everything: what is left still sounds like speech.

    It keeps each sample's low byte, the one `LoudnessModel` reads, and drops the high byte: the
    detector hears the same, but only about -48 dB of the energy is left.
    """

    settled = True

    def start_over(self) -> None:
        pass

    def clean(self, frame: bytes) -> bytes:
        return bytes(b if i % 2 == 0 else 0 for i, b in enumerate(frame))


class Gate:
    """A cleaner that can stop listening, like half-duplex."""

    settled = True

    def __init__(self) -> None:
        self.listening = True

    def start_over(self) -> None:
        pass

    def clean(self, frame: bytes) -> bytes | None:
        return frame if self.listening else None


def make(cleaner: Cleaner | None = None, onset: Onset = Onset.TURN) -> tuple[Ears, Turns]:
    turns = Turns(onset)
    return Ears(turns, cleaner or Trusting(), LoudnessModel()), turns


async def hear(ears: Ears, level: int, windows: int) -> None:
    """`windows` whole windows at one level, delivered in 10 ms frames."""
    pcm = bytes([level]) * (WINDOW_BYTES * windows)
    for i in range(0, len(pcm), MIC_FRAME_BYTES):
        await ears.hear(pcm[i : i + MIC_FRAME_BYTES])
