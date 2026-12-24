"""Finds where the user's speech starts and stops (ADR-0013).

`Silero` scores 32 ms windows; `Endpointer` turns the scores into two edges. They are separate so
the timing rules can be tested with plain numbers.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto
from importlib import resources
from typing import Any, Protocol

import numpy as np
import onnxruntime  # pyright: ignore[reportMissingTypeStubs]  # ships no types

from jarvis.voice.base import IN_RATE

WINDOW = 512  # samples the model expects at 16 kHz
WINDOW_BYTES = WINDOW * 2
WINDOW_S = WINDOW / IN_RATE
_CONTEXT = 64  # samples of the previous window the model wants in front of the next
MODEL_FILE = "silero_vad_16k_op15.onnx"

_ort: Any = onnxruntime


class SpeechModel(Protocol):
    def probability(self, window: bytes) -> float:
        """How likely this window (WINDOW samples) contains speech, 0 to 1."""
        ...

    def reset(self) -> None:
        """Forget the audio so far."""
        ...


class Silero:
    def __init__(self) -> None:
        options = _ort.SessionOptions()
        options.inter_op_num_threads = options.intra_op_num_threads = 1  # 0.25 ms on one core
        model = resources.files("jarvis.audio").joinpath("models", MODEL_FILE).read_bytes()
        self._session: Any = _ort.InferenceSession(
            model, sess_options=options, providers=["CPUExecutionProvider"]
        )
        self._rate = np.array(IN_RATE, dtype=np.int64)
        self.reset()

    def reset(self) -> None:
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._context = np.zeros(_CONTEXT, dtype=np.float32)

    def probability(self, window: bytes) -> float:
        samples = np.frombuffer(window, dtype=np.int16).astype(np.float32) / 32768
        if len(samples) != WINDOW:
            raise ValueError(f"a window is {WINDOW} samples, not {len(samples)}")
        heard = np.concatenate([self._context, samples])
        self._context = heard[-_CONTEXT:]
        out, self._state = self._session.run(
            None, {"input": heard[None], "state": self._state, "sr": self._rate}
        )
        return float(out[0, 0])


class Edge(Enum):
    ONSET = auto()
    END = auto()


@dataclass(frozen=True)
class VadSettings:
    start_probability: float = 0.5
    stop_probability: float = 0.35  # lower than start, so a soft syllable does not end the turn
    onset_s: float = 0.09  # this much speech in a row; a key press is shorter
    end_silence_s: float = 0.4  # ending too early is cheap: see ADR-0019
    patient_s: float = 1.0  # the same after "hey jarvis", where people wait before they go on


class Endpointer:
    def __init__(self, settings: VadSettings | None = None) -> None:
        settings = settings or VadSettings()
        self._settings = settings
        self._onset_windows = max(1, round(settings.onset_s / WINDOW_S))
        self._end_windows = max(1, round(settings.end_silence_s / WINDOW_S))
        self._patient_windows = max(1, round(settings.patient_s / WINDOW_S))
        self.patient = False
        self.reset()

    def reset(self) -> None:
        self.talking = False
        self.patient = False
        self._run = 0  # windows in a row that argue for changing state

    def feed(self, probability: float) -> Edge | None:
        limit = (
            self._settings.stop_probability if self.talking else self._settings.start_probability
        )
        voiced = probability >= limit
        if voiced is self.talking:  # nothing argues for a change
            self._run = 0
            return None
        self._run += 1
        end = self._patient_windows if self.patient else self._end_windows
        if self._run < (end if self.talking else self._onset_windows):
            return None
        self._run = 0
        self.talking = not self.talking
        self.patient = self.patient and self.talking  # for one turn only
        return Edge.ONSET if self.talking else Edge.END
