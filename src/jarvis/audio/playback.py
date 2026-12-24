"""The model's speech on its way to the speaker (implements the session's `Speaker`).

`render()` runs on the audio thread, once per 10 ms block; everything else runs on the event loop.
Because the queue is ours and not the device's, ducking and flushing take effect in the next block
(ADR-0015). Every block handed to the device is also kept for the echo canceller, after the gain,
because that is the sound the microphone will pick up.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable

import numpy as np

from jarvis.audio.loudness import level_db
from jarvis.voice.base import OUT_RATE

DUCKED_GAIN = 0.1  # -20 dB: clearly yielding, still there if the user only coughed
_MAX_PLAYED_BLOCKS = 50  # half a second; only read while the microphone is open


class Playback:
    def __init__(
        self,
        *,
        on_drained: Callable[[], None] = lambda: None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._latency_s: float | None = None  # from render() to the ear; None: no device open
        self._on_drained = on_drained  # called on the audio thread
        self._clock = clock
        self._lock = threading.Lock()
        self._queue = bytearray()
        self._sounding = False
        self._audible_until = 0.0
        self._gain = self._target_gain = 1.0
        self._played: deque[bytes] = deque(maxlen=_MAX_PLAYED_BLOCKS)
        self._last = b""

    def connect(self, latency_s: float) -> None:
        """A device is open and will call `render()`."""
        with self._lock:
            self._latency_s = latency_s

    def disconnect(self) -> None:
        """The device is gone: drop what is queued, and speech that still arrives."""
        with self._lock:
            self._latency_s = None
            self._queue.clear()
            self._sounding = False
        self._played.clear()

    # --- the session's side --------------------------------------------------------------------

    @property
    def playing(self) -> bool:
        with self._lock:
            return bool(self._queue) or self._sounding

    @property
    def unplayed(self) -> int:
        with self._lock:
            return len(self._queue)

    def play(self, pcm: bytes) -> None:
        with self._lock:
            if self._latency_s is not None:
                self._queue += pcm

    def flush(self) -> None:
        with self._lock:
            self._queue.clear()
            self._sounding = False

    def duck(self) -> None:
        self._target_gain = DUCKED_GAIN

    def unduck(self) -> None:
        self._target_gain = 1.0

    @property
    def level_db(self) -> float:
        """How loud Jarvis's voice is right now. From any thread."""
        return level_db(self._last)

    # --- the echo canceller's side -------------------------------------------------------------

    def heard_within(self, seconds: float) -> bool:
        """Was any speech audible in the last `seconds`, even if it has been flushed since?"""
        return self._clock() < self._audible_until + seconds

    def take_played(self) -> list[bytes]:
        """Blocks handed to the device since the last call, oldest first."""
        blocks: list[bytes] = []
        while self._played:
            blocks.append(self._played.popleft())
        return blocks

    # --- the audio thread ----------------------------------------------------------------------

    def render(self, frames: int) -> bytes:
        """The next `frames` samples: speech if any is queued, then silence."""
        size = frames * 2
        now = self._clock()
        with self._lock:
            pcm = bytes(self._queue[:size])
            del self._queue[:size]
            if pcm:
                self._sounding = True
                self._audible_until = now + (self._latency_s or 0.0) + len(pcm) / (OUT_RATE * 2)
            drained = not pcm and self._sounding and now >= self._audible_until
            if drained:
                self._sounding = False
        block = self._apply_gain(pcm).ljust(size, b"\0")
        self._played.append(block)
        self._last = block
        if drained:
            self._on_drained()
        return block

    def _apply_gain(self, pcm: bytes) -> bytes:
        start, end = self._gain, self._target_gain
        self._gain = end
        if not pcm or start == end == 1.0:
            return pcm
        samples = np.frombuffer(pcm, dtype=np.int16)
        ramp = np.linspace(start, end, len(samples), dtype=np.float32)  # no click at the step
        return (samples * ramp).astype(np.int16).tobytes()
