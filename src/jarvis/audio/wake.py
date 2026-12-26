"""Hears "Jarvis" on this machine; what it listens to goes nowhere (ADR-0037, ADR-0047).

Small networks, used the way openWakeWord's own code does: sound to a mel spectrogram, that to an
embedding of the speech every 80 ms, and the last 16 of those to a score. Three networks give one,
each trained by somebody else, and the surest counts: one alone misses too many voices.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import onnxruntime  # pyright: ignore[reportMissingTypeStubs]  # ships no types
from numpy.typing import NDArray

from jarvis.voice.base import IN_RATE

MEL_FILE, EMBEDDING_FILE = "melspectrogram.onnx", "embedding_model.onnx"
WORD_FILE = "hey_jarvis_v0.1.onnx"  # misses every other "Jarvis" without the "hey"
NAME_FILES = "jarvis_v1.onnx", "djar_vis.onnx"
THRESHOLD = 0.5
STEP = 1280  # samples: 80 ms, for which the first network makes 8 rows
STEP_BYTES = STEP * 2
STEP_S = STEP / IN_RATE
_BEFORE = 480  # samples of the last step that the first network wants again
_ROWS = 76  # of the spectrogram, for one embedding
_EMBEDDINGS = 16
_SETTLE_STEPS = 30  # of silence, until nothing is left of how it started

_ort: Any = onnxruntime
_Floats = NDArray[np.float32]


class WakeWord:
    """Raises OSError if a file is missing."""

    def __init__(self, folder: Path, threshold: float = THRESHOLD) -> None:
        self._threshold = threshold
        self._mel, self._embedding, *self._words = (
            _load(folder / name) for name in (MEL_FILE, EMBEDDING_FILE, WORD_FILE, *NAME_FILES)
        )
        self._sound: _Floats = np.zeros(_BEFORE + STEP, dtype=np.float32)
        self._rows: _Floats = np.ones((_ROWS, 32), dtype=np.float32)
        self._embeddings: _Floats = np.zeros((_EMBEDDINGS, 96), dtype=np.float32)
        self._partial = bytearray()
        for _ in range(_SETTLE_STEPS):
            self.score(bytes(STEP_BYTES))
        self._silence = self._sound, self._rows, self._embeddings

    def reset(self) -> None:
        """Forget the sound so far, as if it had been quiet."""
        self._sound, self._rows, self._embeddings = self._silence
        self._partial.clear()

    def hear(self, pcm: bytes) -> bool:
        """Whether somebody has just said it."""
        self._partial += pcm
        heard = False
        while len(self._partial) >= STEP_BYTES:
            step = bytes(self._partial[:STEP_BYTES])
            del self._partial[:STEP_BYTES]
            heard = self.score(step) >= self._threshold or heard
        return heard

    def score(self, step: bytes) -> float:
        """How likely the name has just ended, 0 to 1, after STEP more samples."""
        samples = np.frombuffer(step, dtype=np.int16).astype(np.float32)
        self._sound = np.concatenate([self._sound[-_BEFORE:], samples])
        rows = _run(self._mel, self._sound[None]).reshape(-1, 32) / 10 + 2
        self._rows = np.concatenate([self._rows, rows])[-_ROWS:]
        embedding = _run(self._embedding, self._rows[None, :, :, None]).reshape(1, 96)
        self._embeddings = np.concatenate([self._embeddings[1:], embedding])
        last = self._embeddings[None]
        return max(float(_run(word, last).ravel()[0]) for word in self._words)


def _load(path: Path) -> Any:
    options = _ort.SessionOptions()
    options.inter_op_num_threads = options.intra_op_num_threads = 1
    return _ort.InferenceSession(
        path.read_bytes(), sess_options=options, providers=["CPUExecutionProvider"]
    )


def _run(session: Any, value: _Floats) -> Any:
    return session.run(None, {session.get_inputs()[0].name: value})[0]
