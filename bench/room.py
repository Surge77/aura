"""A room without devices: `AudioStreams` for the bench, after spike E.

A thread stands in for both audio callbacks. Every 10 ms it takes a block from playback and hands
over a microphone frame: room tone, the recorded user when one is speaking, and, on speakers,
AURA's own voice as a laptop microphone hears it (delayed, smeared and halved). On headphones the
microphone hears none of AURA.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

import numpy as np
import numpy.typing as npt

MIC, OUT = 160, 240  # samples per 10 ms at 16 and 24 kHz
DELAY_S, SPEAKER_GAIN = 0.06, 0.5
VOICED = 500  # 16-bit peak that counts as speech when trimming a recording


def trimmed(speech: npt.NDArray[np.int16]) -> npt.NDArray[np.int16]:
    """Without trailing silence: the feed then ends where the speech does."""
    voiced = np.flatnonzero(np.abs(speech.astype(np.int32)) > VOICED)
    return speech[: voiced[-1] + 1] if len(voiced) else speech


class Room:
    def __init__(
        self,
        render: Callable[[int], bytes],
        on_frame: Callable[[bytes], None],
        *,
        speakers: bool,
        on_said: Callable[[], None],
    ) -> None:
        self._render = render
        self._on_frame = on_frame
        self._gain = SPEAKER_GAIN if speakers else 0.0
        self._on_said = on_said  # called on the room's thread when a recording ends
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._user = np.zeros(0)

    def say(self, speech: npt.NDArray[np.int16]) -> None:
        with self._lock:
            self._user = speech.astype(np.float64)

    @property
    def saying(self) -> bool:
        with self._lock:
            return len(self._user) > 0

    def open(self) -> float:
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return 0.02

    def close(self) -> None:
        self._stop.set()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(1)

    def _run(self) -> None:
        decay = np.exp(-np.arange(MIC * 3) / 96.0)
        decay /= decay.sum()
        start = round(DELAY_S * 16_000)
        air = np.zeros(start + MIC * 4)  # sound on its way to the microphone
        rng = np.random.default_rng(3)
        at = np.linspace(0, OUT - 1, MIC)
        due = time.perf_counter()
        while not self._stop.is_set():
            block = np.frombuffer(self._render(OUT), dtype=np.int16).astype(np.float64)
            if self._gain:
                echo = np.convolve(np.interp(at, np.arange(OUT), block), decay) * self._gain
                air[start : start + len(echo)] += echo
            mic = air[:MIC] + rng.normal(0, 30, MIC)
            air = np.concatenate([air[MIC:], np.zeros(MIC)])
            with self._lock:
                said, self._user = self._user[:MIC], self._user[MIC:]
                ended = len(said) > 0 and len(self._user) == 0
            mic[: len(said)] += said
            self._on_frame(np.clip(mic, -32768, 32767).astype(np.int16).tobytes())
            if ended:
                self._on_said()
            due += 0.01
            time.sleep(max(0.0, due - time.perf_counter()))
