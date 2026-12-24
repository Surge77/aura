"""Echo handling, with the real WebRTC canceller and a simulated room (no audio device)."""

from __future__ import annotations

from typing import Any

import numpy as np
import numpy.typing as npt
import pytest

from jarvis.audio.echo import (
    MIC_FRAME_BYTES,
    EchoCanceller,
    EchoMode,
    HalfDuplex,
    Trusting,
    make_cleaner,
)
from jarvis.audio.playback import Playback
from jarvis.audio.vad import WINDOW, Silero
from speech import Samples, at_microphone_rate, frames, load, silence

MIC_FRAME = MIC_FRAME_BYTES // 2
OUT_BLOCK = 240


def room(played: Samples, *, delay_s: float = 0.06, gain: float = 0.5) -> npt.NDArray[np.float64]:
    """What the microphone picks up of `played`: late, smeared, quieter, over room tone."""
    decay = np.exp(-np.arange(480) / 96.0)
    decay /= decay.sum()
    numpy: Any = np  # its stubs leave convolve's result partly unknown
    echo: npt.NDArray[np.float64] = numpy.convolve(at_microphone_rate(played), decay) * gain
    late = np.concatenate([np.zeros(round(delay_s * 16_000)), echo])
    tone = silence(len(played) / 24_000).astype(np.float64)
    return late[: len(tone)] + tone


def run(
    cleaner: Any, playback: Playback, played: Samples, heard: npt.NDArray[np.float64]
) -> Samples:
    playback.connect(latency_s=0.02)
    playback.play(played.tobytes())
    mic = np.clip(heard, -32768, 32767).astype(np.int16)
    out = bytearray()
    for frame in frames(mic, MIC_FRAME):
        playback.render(OUT_BLOCK)
        out += cleaner.clean(frame) or b"\0" * len(frame)
    return np.frombuffer(bytes(out), dtype=np.int16)


def speech_windows(samples: Samples) -> int:
    model = Silero()
    return sum(model.probability(w) > 0.5 for w in frames(samples, WINDOW))


@pytest.mark.parametrize("delay_s", [0.02, 0.2])
def test_the_canceller_removes_jarvis_own_voice(delay_s: float) -> None:
    played, playback = load("answer"), Playback()
    heard = room(played, delay_s=delay_s)

    cleaned = run(EchoCanceller(playback), playback, played, heard)

    settled = slice(16_000, len(cleaned))  # it needs up to a second to learn the room
    before = float(np.mean(heard[settled] ** 2))
    after = float(np.mean(cleaned[settled].astype(np.float64) ** 2))
    assert 10 * np.log10(before / after) > 15  # ADR-0004's bar; measured 24 dB
    assert speech_windows(heard.astype(np.int16)) > 100
    assert speech_windows(cleaned) == 0  # so Jarvis never interrupts itself


def test_the_canceller_keeps_the_user_talking_over_jarvis() -> None:
    played, playback = load("answer"), Playback()
    heard = room(played)
    question = at_microphone_rate(load("question"))
    heard[48_000 : 48_000 + len(question)] += question * 0.6

    cleaned = run(EchoCanceller(playback), playback, played, heard)

    assert speech_windows(cleaned[:48_000]) == 0
    assert speech_windows(cleaned[48_000:]) > 30  # about 2 s of speech is 60 windows


@pytest.mark.parametrize("starts_over", [True, False])
def test_a_second_conversation_does_not_hear_jarvis_either(starts_over: bool) -> None:
    """Between two conversations the microphone goes on without the speaker."""
    playback = Playback()
    canceller = EchoCanceller(playback)
    pause = np.zeros(36_000, dtype=np.int16)

    def first_second(played: Samples) -> float:
        """How much it removes of Jarvis's first second, in dB."""
        heard = room(played, delay_s=0.02)
        cleaned = run(canceller, playback, played, heard).astype(np.float64)
        loud = np.flatnonzero(np.abs(heard) > 500)[0]
        part = slice(loud, loud + 16_000)
        return float(10 * np.log10(np.mean(heard[part] ** 2) / np.mean(cleaned[part] ** 2)))

    first_second(np.concatenate([load("answer"), pause]))
    if starts_over:
        canceller.start_over()
    for frame in frames(silence(1.5), MIC_FRAME):
        canceller.clean(frame)
    removed = first_second(np.concatenate([pause[:14_400], load("answer")]))
    assert removed > 20 if starts_over else removed < 15  # the second: why it has to


def test_it_is_settled_after_a_second_of_jarvis_voice() -> None:
    playback = Playback()
    canceller = EchoCanceller(playback)
    quiet, answer = np.zeros(48_000, dtype=np.int16), load("answer")
    run(canceller, playback, quiet, room(quiet))
    assert canceller.settled  # nothing to mistake for the user yet
    run(canceller, playback, answer[:12_000], room(answer[:12_000]))
    assert not canceller.settled
    run(canceller, playback, answer, room(answer))
    assert canceller.settled
    canceller.start_over()
    run(canceller, playback, answer[:12_000], room(answer[:12_000]))
    assert not canceller.settled


def broken(frame: bytes) -> bytes:
    raise RuntimeError("apm error")


def test_a_failing_canceller_becomes_half_duplex(monkeypatch: pytest.MonkeyPatch) -> None:
    playback = Playback()
    playback.connect(latency_s=0.02)
    canceller = EchoCanceller(playback)

    monkeypatch.setattr(canceller, "_cancel", broken)
    frame = b"\1\0" * MIC_FRAME

    assert canceller.clean(frame) == frame
    playback.play(b"\1\0" * OUT_BLOCK)
    playback.render(OUT_BLOCK)
    assert canceller.clean(frame) is None  # Jarvis is speaking


def test_one_that_breaks_while_it_learns_does_not_wait_to_have_learnt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    playback = Playback()
    canceller = EchoCanceller(playback)
    answer = load("answer")[:12_000]
    run(canceller, playback, answer, room(answer))
    assert not canceller.settled
    monkeypatch.setattr(canceller, "_cancel", broken)
    canceller.clean(b"\1\0" * MIC_FRAME)
    assert canceller.settled


def test_half_duplex_listens_only_once_the_room_is_quiet() -> None:
    now = [10.0]
    playback = Playback(clock=lambda: now[0])
    playback.connect(latency_s=0.02)
    cleaner = HalfDuplex(playback)
    frame = b"\1\0" * MIC_FRAME
    assert cleaner.clean(frame) == frame

    playback.play(b"\1\0" * OUT_BLOCK)
    playback.render(OUT_BLOCK)
    assert cleaner.clean(frame) is None
    now[0] += 0.5
    assert cleaner.clean(frame) == frame


def test_each_mode_has_its_cleaner() -> None:
    playback = Playback()

    assert isinstance(make_cleaner(EchoMode.OFF, playback), Trusting)
    assert isinstance(make_cleaner(EchoMode.CANCEL, playback), EchoCanceller)
    assert isinstance(make_cleaner(EchoMode.HALF_DUPLEX, playback), HalfDuplex)
