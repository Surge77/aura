"""The microphone while there is no conversation: waits for "hey jarvis", and keeps nothing else.

The wake word's networks cost 12 % of a core, so they only run while somebody is talking: the
speech detector, thirty times cheaper, says when.
"""

from __future__ import annotations

from collections import deque
from typing import Protocol

from jarvis.audio.echo import FRAME_S
from jarvis.audio.vad import WINDOW_BYTES, WINDOW_S, SpeechModel

KEPT_S = 1.5  # sent once the words were said: they, and what followed in the same breath
_LEAD_S = 0.5  # the detector is late, and the "h" of "hey" is soft
_HANGOVER_S = 1.0  # between "hey" and "jarvis", and until the networks have made up their mind
_SPEECH = 0.3


class Word(Protocol):
    def hear(self, pcm: bytes) -> bool: ...

    def reset(self) -> None: ...


class Standby:
    def __init__(self, word: Word, speech: SpeechModel) -> None:
        self._word = word
        self._speech = speech
        self._recent: deque[bytes] = deque(maxlen=round(KEPT_S / FRAME_S))
        self._window = bytearray()
        self._awake_s = 0.0

    def reset(self) -> None:
        self._word.reset()
        self._speech.reset()
        self._recent.clear()
        self._window.clear()
        self._awake_s = 0.0

    def hear(self, frame: bytes) -> list[bytes]:
        """One 10 ms frame. The latest ones, with the words in them, if they were just said."""
        self._recent.append(frame)
        was_awake = self._awake_s > 0
        self._listen_for_speech(frame)
        if self._awake_s <= 0:
            if was_awake:
                self._word.reset()
            return []
        new = frame if was_awake else b"".join([*self._recent][-round(_LEAD_S / FRAME_S) :])
        if not self._word.hear(new):
            return []
        said = [*self._recent]
        self.reset()
        return said

    def _listen_for_speech(self, frame: bytes) -> None:
        self._window += frame
        while len(self._window) >= WINDOW_BYTES:
            window = bytes(self._window[:WINDOW_BYTES])
            del self._window[:WINDOW_BYTES]
            if self._speech.probability(window) >= _SPEECH:
                self._awake_s = _HANGOVER_S
            else:
                self._awake_s -= WINDOW_S
