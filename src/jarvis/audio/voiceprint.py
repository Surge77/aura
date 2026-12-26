"""Turns speech into a point that is close to other speech of the same person (ADR-0045).

The network is CAM++ of Alibaba's 3D-Speaker (Apache 2.0). It wants the speech as a log-mel
spectrogram made the way Kaldi makes it, which is what `_spectrogram` does.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import onnxruntime  # pyright: ignore[reportMissingTypeStubs]  # ships no types
from numpy.typing import NDArray

from jarvis.voice.base import IN_RATE

VOICE_FILE = "3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx"
SIZE = 192  # numbers that make a voice
SHORTEST = 1600  # samples: with less there is nothing to compare
_FRAME, _STEP, _FFT, _BANDS = 400, 160, 512, 80  # 25 ms, 10 ms
_LOWEST_HZ, _PRE_EMPHASIS = 20.0, 0.97

_ort: Any = onnxruntime
Floats = NDArray[np.float32]
Doubles = NDArray[np.float64]


class VoiceModel:
    """Raises OSError if the file is missing."""

    def __init__(self, folder: Path) -> None:
        options = _ort.SessionOptions()
        options.inter_op_num_threads = 1
        options.intra_op_num_threads = 2
        self._network: Any = _ort.InferenceSession(
            (folder / VOICE_FILE).read_bytes(),
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )
        self._input = self._network.get_inputs()[0].name

    def voice(self, pcm: bytes) -> Floats:
        """Two of these, multiplied: 1 is the same voice, 0 has nothing to do with it."""
        samples: Floats = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
        rows = _spectrogram(samples / np.float32(32768))
        found = self._network.run(None, {self._input: rows[None]})[0][0]
        return _unit(np.asarray(found, dtype=np.float32))


def average(voices: Sequence[Floats]) -> Floats:
    return _unit(np.mean(np.stack(voices), axis=0, dtype=np.float32))


def alike(one: Floats, other: Floats) -> float:
    return float(np.dot(one, other))


def _unit(vector: Floats) -> Floats:
    return vector / max(float(np.linalg.norm(vector)), 1e-9)


def _mel(hz: Doubles) -> Doubles:
    return 1127 * np.log(1 + hz / 700)


def _bank() -> Floats:
    """How much each frequency of the FFT counts for each band: triangles, evenly spaced in mel."""
    lowest, highest = _mel(np.array([_LOWEST_HZ, IN_RATE / 2]))
    edges: Doubles = np.linspace(float(lowest), float(highest), _BANDS + 2)
    low, middle, high = edges[:-2, None], edges[1:-1, None], edges[2:, None]
    each = _mel(np.arange(_FFT // 2) * IN_RATE / _FFT)
    rising, falling = (each - low) / (middle - low), (high - each) / (high - middle)
    return np.maximum(0, np.minimum(rising, falling)).T.astype(np.float32)


_BANK = _bank()
_WINDOW = ((0.5 - 0.5 * np.cos(2 * np.pi * np.arange(_FRAME) / (_FRAME - 1))) ** 0.85).astype(
    np.float32
)


def _spectrogram(samples: Floats) -> Floats:
    if len(samples) < SHORTEST:
        raise ValueError(f"at least {SHORTEST} samples, not {len(samples)}")
    frames = np.lib.stride_tricks.sliding_window_view(samples, _FRAME)[::_STEP]
    frames = frames - frames.mean(axis=1, keepdims=True)
    before = np.concatenate([frames[:, :1], frames[:, :-1]], axis=1)
    spectrum = np.fft.rfft((frames - _PRE_EMPHASIS * before) * _WINDOW, _FFT)
    power = (np.abs(spectrum[:, : _FFT // 2]) ** 2).astype(np.float32)
    bands = np.log(np.maximum(power @ _BANK, np.finfo(np.float32).eps))
    return (bands - bands.mean(axis=0)).astype(np.float32)  # without the sound of the room
