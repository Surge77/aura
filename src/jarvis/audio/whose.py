"""Is it the user who is talking? Asked while they talk, and answered as early as it can be.

The longer somebody speaks, the surer the answer (ADR-0045). So a voice that is clearly the user's
passes at once; one that is not gets more time, until it stops. Then a little speech has to be a
little like the user's, and a lot of it has to be like it: "stop" is too short to know better.
"""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Callable, Sequence

import numpy as np

from jarvis.audio.vad import WINDOW_S
from jarvis.voice.base import IN_RATE

Score = Callable[[bytes], float]  # how much like the user's voice this is, 0 to 1

SURE = 0.54
# What is enough when no more speech is coming, by its seconds.
_SECONDS = (0.3, 0.4, 0.6, 0.8, 1.0, 1.5, 2.0)
_ENOUGH = (0.25, 0.28, 0.35, 0.41, 0.45, 0.50, SURE)
_CALL = 0.25  # "Jarvis" alone is half a second; the question that follows is checked with it
_FIRST_S = 0.4  # of speech, before the first try
_AGAIN_S = 0.4
SPAN_S = 2.0  # the latest of it: more takes longer, and somebody else may have begun
_LEAD = 5  # windows of the onset: the lead over Jarvis is mostly Jarvis
_NO_S = 1.5  # after this much, a no is a no, until the voice changes
_WORTH_TELLING_S = 0.8  # less may have been a cough
_IF_WRONG = "If it was you: jarvis voice learn"
_QUIET = 0.1  # of the loudest: what is below it is not the call


def enough(seconds: float) -> float:
    """How much like the user it has to be, if this is all there is."""
    return float(np.interp(seconds, _SECONDS, _ENOUGH))


class Whose:
    def __init__(self, score: Score) -> None:
        self._score = score
        self.tell: Callable[[str], None] = lambda text: None  # the user, who may have been refused
        self.last: float | None = None  # how alike the last voice was that passed, for the log
        self.start_over()

    def start_over(self) -> None:
        """A new conversation."""
        self._told = False
        self.start()

    def start(self) -> None:
        """Somebody starts to talk."""
        self._windows: deque[bytes] = deque(maxlen=round(SPAN_S / WINDOW_S))
        self._quiet = 0  # windows since the last speech
        self._spoken_s = 0.0
        self._next_s = _FIRST_S
        self._yes = False

    @property
    def no(self) -> bool:
        """It is somebody else, as far as anyone can tell by now."""
        return not self._yes and self._spoken_s >= _NO_S

    def hear(self, windows: Sequence[bytes], *, speech: bool) -> None:
        self._windows.extend(windows[-_LEAD:])
        self._quiet = 0 if speech else self._quiet + 1
        if speech:
            self._spoken_s += len(windows[-_LEAD:]) * WINDOW_S

    async def users(self, *, over: bool = False) -> bool:
        """Whether it is the user's voice. `over`: no more is coming, so decide."""
        if self._yes or (not over and self._spoken_s < self._next_s):
            return self._yes
        self._next_s = self._spoken_s + _AGAIN_S
        said = b"".join([*self._windows][: len(self._windows) - self._quiet])
        seconds = len(said) / 2 / IN_RATE
        if seconds < _SECONDS[0]:
            return False
        score = await asyncio.to_thread(self._score, said)
        self._yes = score >= (enough(seconds) if over else SURE)
        if self._yes:
            self.last = round(score, 2)
        if over and not self._yes and not self._told and seconds >= _WORTH_TELLING_S:
            self._told = True
            self.tell(f"I heard somebody, but not you. {_IF_WRONG}")
        return self._yes

    async def called(self, pcm: bytes) -> bool:
        """Whether it may have been the user who said "Jarvis" in this."""
        yes = await asyncio.to_thread(self._score, _without_quiet(pcm)) >= _CALL
        if not yes:
            self.tell(f'Somebody said "Jarvis", but not you. {_IF_WRONG}')
        return yes


def _without_quiet(pcm: bytes) -> bytes:
    """Without the quiet before the first loud moment and after the last one."""
    step = IN_RATE // 100
    samples = np.frombuffer(pcm, dtype=np.int16)
    blocks = samples[: len(samples) // step * step].reshape(-1, step).astype(np.float64)
    levels = np.sqrt((blocks**2).mean(axis=1))
    loud = np.flatnonzero(levels > _QUIET * np.percentile(levels, 95))
    if not len(loud):
        return pcm
    said = samples[max(0, loud[0] - 5) * step : (loud[-1] + 1) * step]
    return said.tobytes() if len(said) >= _SECONDS[0] * IN_RATE else pcm
