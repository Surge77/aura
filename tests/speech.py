"""Recorded speech for audio tests (the model's own voice, generated for this repository)."""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np
import numpy.typing as npt

from jarvis.voice.base import IN_RATE, OUT_RATE

Samples = npt.NDArray[np.int16]
FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> Samples:
    """A fixture at 24 kHz: "question" (2.2 s) or "answer" (5.8 s)."""
    with wave.open(str(FIXTURES / f"{name}_24k.wav")) as file:
        return np.frombuffer(file.readframes(file.getnframes()), dtype=np.int16)


def at_microphone_rate(speech: Samples) -> Samples:
    count = len(speech) * IN_RATE // OUT_RATE
    at = np.linspace(0, len(speech) - 1, count)
    return np.interp(at, np.arange(len(speech)), speech.astype(np.float64)).astype(np.int16)


def silence(seconds: float, *, noise: float = 30.0) -> Samples:
    """Microphone-rate room tone."""
    rng = np.random.default_rng(7)
    return rng.normal(0, noise, round(seconds * IN_RATE)).astype(np.int16)


def frames(samples: Samples, size: int) -> list[bytes]:
    """Whole frames of `size` samples; a short last one is dropped."""
    return [samples[i : i + size].tobytes() for i in range(0, len(samples) - size + 1, size)]
