"""Listens for the user and sends only their speech to the session (ADR-0019).

Frames arrive every 10 ms, are cleaned of AURA's own voice, and are judged in 32 ms windows.
Nothing leaves the machine until speech starts; then the moments before it are sent too, because
a word's first consonant is usually over before any detector is sure.
"""

from __future__ import annotations

from collections import deque
from typing import Protocol

from aura.audio.echo import Cleaner
from aura.audio.vad import WINDOW_BYTES, WINDOW_S, Edge, Endpointer, SpeechModel

PRE_ROLL_S = 0.3


class Turns(Protocol):
    """The part of the session that takes the user's speech."""

    def voice_onset(self) -> bool: ...

    async def send_audio(self, pcm: bytes) -> None: ...

    async def end_turn(self) -> None: ...


class Ears:
    def __init__(
        self,
        turns: Turns,
        cleaner: Cleaner,
        model: SpeechModel,
        endpointer: Endpointer | None = None,
    ) -> None:
        self._turns = turns
        self._cleaner = cleaner
        self._model = model
        self._endpointer = endpointer or Endpointer()
        self._partial = bytearray()
        self._recent: deque[bytes] = deque(maxlen=round(PRE_ROLL_S / WINDOW_S))

    @property
    def talking(self) -> bool:
        return self._endpointer.talking

    async def hear(self, frame: bytes) -> None:
        """One 10 ms microphone frame."""
        clean = self._cleaner.clean(frame)
        if clean is None:  # half-duplex, and AURA has the floor
            await self.finish()
            return
        self._partial += clean
        while len(self._partial) >= WINDOW_BYTES:
            window = bytes(self._partial[:WINDOW_BYTES])
            del self._partial[:WINDOW_BYTES]
            await self._judge(window)

    async def finish(self) -> None:
        """Stop listening to this utterance, ending the turn if one was under way."""
        was_talking = self.talking
        self.forget()
        if was_talking:
            await self._turns.end_turn()

    def forget(self) -> None:
        """Drop everything heard so far."""
        self._endpointer.reset()
        self._model.reset()
        self._partial.clear()
        self._recent.clear()

    async def _judge(self, window: bytes) -> None:
        self._recent.append(window)
        edge = self._endpointer.feed(self._model.probability(window))
        if edge is Edge.ONSET:
            self._turns.voice_onset()  # if it refuses the turn, it also drops the audio below
        if self.talking or edge is Edge.END:
            while self._recent:
                await self._turns.send_audio(self._recent.popleft())
        if edge is Edge.END:
            await self._turns.end_turn()
