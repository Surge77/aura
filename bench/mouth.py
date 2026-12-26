"""Real devices for the bench: Jarvis's own microphone and speaker streams, plus a mouth.

The mouth is a second output stream on the same speaker that plays the recorded question out loud,
so the real microphone hears it across the real room, with Jarvis's voice and its echo. It is not
mixed into Jarvis's output: the echo canceller would then remove the question as Jarvis's own voice.

`on_said` fires when the last sample is handed to the device, so the trace's end of speech is early
by the device's output latency (tens of ms); first_sound is measured at the same point, so the
two errors cancel. It gets the question's level at the microphone (RMS of the raw signal while it
played): the speaker volume is the user's to change, and a quiet question is a different test.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

import numpy as np
import numpy.typing as npt
import sounddevice  # pyright: ignore[reportMissingTypeStubs]  # ships no types

from jarvis.audio.devices import AudioStreams, Device

_sd: Any = sounddevice
RATE, BLOCK = 16_000, 160


class Mouth:
    stale = False

    def lost(self) -> None:
        raise RuntimeError("the bench stood still")

    def __init__(
        self, streams: AudioStreams, speaker: Device, *, on_said: Callable[[float], None]
    ) -> None:
        self._streams = streams
        self._speaker = speaker
        self._on_said = on_said  # called on the audio thread
        self._lock = threading.Lock()
        self._user = np.zeros(0, np.int16)
        self._stream: Any = None
        self._energy = self._samples = 0.0  # the microphone while the question plays

    def hear(self, frame: bytes) -> None:
        """A raw microphone frame (the input thread)."""
        with self._lock:
            if len(self._user):
                samples = np.frombuffer(frame, np.int16).astype(np.float64)
                self._energy += float(np.dot(samples, samples))
                self._samples += len(samples)

    def say(self, speech: npt.NDArray[np.int16]) -> None:
        with self._lock:
            self._user = speech.copy()
            self._energy = self._samples = 0.0

    @property
    def saying(self) -> bool:
        with self._lock:
            return len(self._user) > 0

    def open(self) -> float:
        latency = self._streams.open()
        self._stream = _sd.RawOutputStream(
            device=self._speaker.index,
            samplerate=RATE,
            channels=1,
            dtype="int16",
            blocksize=BLOCK,
            latency="low",
            callback=self._write,
            extra_settings=_sd.WasapiSettings(auto_convert=True),
        )
        self._stream.start()
        return latency

    def listen(self) -> None:
        """Only for the wake word, which bench/wake.py measures by itself."""

    def close(self) -> None:
        stream, self._stream = self._stream, None
        if stream is not None:
            stream.close()
        self._streams.close()

    def _write(self, out: Any, frames: int, time: Any, status: Any) -> None:
        with self._lock:
            said, self._user = self._user[:frames], self._user[frames:]
            ended = len(said) > 0 and len(self._user) == 0
            level = (self._energy / self._samples) ** 0.5 if self._samples else 0.0
        block = np.zeros(frames, np.int16)
        block[: len(said)] = said
        out[:] = block.tobytes()
        if ended:
            self._on_said(level)
