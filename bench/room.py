"""A room without devices: `AudioStreams` for the bench, after spike E.

A thread stands in for both audio callbacks. Every 10 ms it takes a block from playback and hands
over a microphone frame: room tone, the recorded user when one is speaking, Jarvis's own voice as
the microphone hears it, and other people if there are any. What reaches the microphone depends
on the `Acoustics`: on headphones, none of Jarvis; on `LAPTOP`, the levels, echo and reverberation
measured out loud on 2026-12-22, where Jarvis is as loud at the microphone as the user.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

MIC, OUT = 160, 240  # samples per 10 ms at 16 and 24 kHz
DELAY_S = 0.06
VOICED = 500  # 16-bit peak that counts as speech when trimming a recording

Samples = npt.NDArray[np.int16]
Floats = npt.NDArray[np.float64]


@dataclass(frozen=True)
class Acoustics:
    """Gains from full scale to the microphone."""

    user: float = 1.0
    echo: float = 0.0  # Jarvis's own voice
    people: float = 0.0  # other people talking to each other
    noise: float = 30.0  # RMS of a hiss
    hum: float = 0.0  # RMS of a low rumble: fans, traffic
    reverb_s: float = 0.03  # time for an echo to fade by 60 dB
    reverb: float = 0.0  # reverberant energy, relative to the direct sound


HEADPHONES = Acoustics()
SPEAKERS = Acoustics(echo=0.5)
LAPTOP = Acoustics(user=0.1, echo=0.12, noise=20.0, hum=112.0, reverb_s=0.35, reverb=0.5)


def trimmed(speech: Samples) -> Samples:
    """Without trailing silence: the feed then ends where the speech does."""
    voiced = np.flatnonzero(np.abs(speech.astype(np.int32)) > VOICED)
    return speech[: voiced[-1] + 1] if len(voiced) else speech


def impulse(acoustics: Acoustics, seed: int, *, direct: float = 1.0) -> Floats:
    """What the room does to one click: the click, then a fading random tail."""
    n = max(MIC, round(acoustics.reverb_s * 16_000))
    fade = np.exp(-6.9 * np.arange(n) / n)
    if not acoustics.reverb:
        smear = np.exp(-np.arange(MIC * 3) / 96.0)
        return smear / smear.sum()
    tail = np.random.default_rng(seed).normal(0, 1, n) * fade
    tail *= np.sqrt(acoustics.reverb / np.dot(tail, tail))
    tail[0] = direct
    return tail


def rumble(rms: float, seconds: int = 20) -> Floats:
    """Low-frequency noise, falling off above 120 Hz as the real room's does."""
    spectrum = np.fft.rfft(np.random.default_rng(9).normal(0, 1, 16_000 * seconds))
    spectrum /= np.maximum(np.fft.rfftfreq(16_000 * seconds, 1 / 16_000) / 120, 1)
    noise = np.fft.irfft(spectrum)
    return noise * rms / np.sqrt(np.mean(noise**2))


class Sound:
    """One source on its way to the microphone through the room, 10 ms at a time."""

    def __init__(self, response: Floats, delay_s: float = 0.0) -> None:
        self._response = response
        self._start = round(delay_s * 16_000)
        self._air = np.zeros(self._start + MIC + len(response))

    def through(self, block: Floats) -> Floats:
        if block.any():
            heard = np.convolve(block, self._response)
            self._air[self._start : self._start + len(heard)] += heard
        out = self._air[:MIC].copy()
        self._air = np.concatenate([self._air[MIC:], np.zeros(MIC)])
        return out


class Room:
    stale = False

    def lost(self) -> None:
        raise RuntimeError("the bench stood still")

    def __init__(
        self,
        render: Callable[[int], bytes],
        on_frame: Callable[[bytes], None],
        *,
        acoustics: Acoustics,
        on_said: Callable[[], None],
        people: Sequence[Samples] = (),
    ) -> None:
        self._render = render
        self._on_frame = on_frame
        self._acoustics = acoustics
        self._on_said = on_said  # called on the room's thread when a recording ends
        self._people = _conversation(people) if len(people) else np.zeros(0)
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._user = np.zeros(0)

    def say(self, speech: Samples) -> None:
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

    def listen(self) -> None:
        """Only for the wake word, which bench/wake.py measures by itself."""

    def close(self) -> None:
        self._stop.set()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(1)

    def _run(self) -> None:
        room = self._acoustics
        echo = Sound(impulse(room, 1), DELAY_S)
        user = Sound(impulse(room, 2) if room.reverb else np.ones(1))
        people = Sound(impulse(room, 3, direct=0.5))  # farther away: mostly the room's sound
        rng = np.random.default_rng(3)
        hum = rumble(room.hum)
        at = np.linspace(0, OUT - 1, MIC)
        due = time.perf_counter()
        spoken = blocks = 0
        while not self._stop.is_set():
            block = np.frombuffer(self._render(OUT), dtype=np.int16).astype(np.float64)
            mic = rng.normal(0, room.noise, MIC) + hum[blocks * MIC % len(hum) :][:MIC]
            blocks += 1
            mic += echo.through(np.interp(at, np.arange(OUT), block) * room.echo)
            with self._lock:
                said, self._user = self._user[:MIC], self._user[MIC:]
                ended = len(said) > 0 and len(self._user) == 0
            mic += user.through(np.pad(said, (0, MIC - len(said))) * room.user)
            if len(self._people):
                chat = self._people[spoken : spoken + MIC]
                spoken = (spoken + MIC) % (len(self._people) - MIC)
                mic += people.through(chat * room.people)
            self._on_frame(np.clip(mic, -32768, 32767).astype(np.int16).tobytes())
            if ended:
                self._on_said()
            due += 0.01
            time.sleep(max(0.0, due - time.perf_counter()))


def _conversation(voices: Sequence[Samples]) -> Floats:
    """People taking turns, with pauses of up to a second, on a loop."""
    rng = np.random.default_rng(4)
    parts: list[Floats] = []
    for voice in voices:
        parts += [voice.astype(np.float64), np.zeros(int(rng.uniform(0.1, 1.0) * 16_000))]
    return np.concatenate([*parts, np.zeros(MIC)])
