"""Listens for the user and sends only their speech to the session (ADR-0019, ADR-0022).

Frames arrive every 10 ms, are cleaned of AURA's own voice, and are judged in 32 ms windows.
Nothing leaves the machine until speech starts; then the moments before it are sent too, because
a word's first consonant is usually over before any detector is sure.

Over AURA's voice, speech is held back until it is confirmed as the user's: echo the canceller
missed also sounds like speech to the detector, but the canceller removed most of its energy.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from typing import Protocol

import numpy as np

from aura.audio.echo import Cleaner
from aura.audio.vad import WINDOW_BYTES, WINDOW_S, Edge, Endpointer, SpeechModel, VadSettings
from aura.session.ports import Onset

PRE_ROLL_S = 0.3
_LOOK_BACK_FRAMES = 10  # 100 ms of energy before the onset counts towards the barge-in


class Turns(Protocol):
    """The part of the session that takes the user's speech."""

    def voice_onset(self) -> Onset: ...

    def confirm_barge_in(self) -> None: ...

    def dismiss_barge_in(self) -> None: ...

    async def send_audio(self, pcm: bytes) -> None: ...

    async def end_turn(self) -> None: ...


@dataclass(frozen=True)
class BargeInRule:
    """When speech over AURA is the user's. Out-loud bench, 2026-12-21: strays (echo residue)
    kept -10 to -23 dB of the microphone's energy and lasted under 0.5 s; spoken interruptions
    kept -1 to -6 dB."""

    short_s: float = 0.25  # enough for "stop", if the canceller left most of it
    kept_db: float = -8.0
    long_s: float = 0.6  # this much speech is the user's whatever the canceller did


class Ears:
    def __init__(
        self,
        turns: Turns,
        cleaner: Cleaner,
        model: SpeechModel,
        endpointer: Endpointer | None = None,
        rule: BargeInRule | None = None,
    ) -> None:
        self._turns = turns
        self._cleaner = cleaner
        self._model = model
        self._endpointer = endpointer or Endpointer()
        self._rule = rule or BargeInRule()
        self._voiced = VadSettings().start_probability
        self._onset_s = VadSettings().onset_s
        self._partial = bytearray()
        self._recent: deque[bytes] = deque(maxlen=round(PRE_ROLL_S / WINDOW_S))
        self._outbox: list[bytes] = []  # speech not yet sent
        self._energy: deque[tuple[float, float]] = deque(maxlen=_LOOK_BACK_FRAMES)
        self._tentative = False  # over AURA, not yet confirmed
        self._spoken_s = 0.0
        self._mic = self._kept = 0.0  # energy since the tentative onset: heard, and left by echo

    @property
    def talking(self) -> bool:
        return self._endpointer.talking

    async def hear(self, frame: bytes) -> None:
        """One 10 ms microphone frame."""
        clean = self._cleaner.clean(frame)
        if clean is None:  # half-duplex, and AURA has the floor
            await self.finish()
            return
        energy = (_energy(frame), _energy(clean))
        self._energy.append(energy)
        if self._tentative:
            self._mic += energy[0]
            self._kept += energy[1]
        self._partial += clean
        while len(self._partial) >= WINDOW_BYTES:
            window = bytes(self._partial[:WINDOW_BYTES])
            del self._partial[:WINDOW_BYTES]
            await self._judge(window)

    async def finish(self) -> None:
        """Stop listening to this utterance, ending the turn if one was under way."""
        was_talking, was_tentative = self.talking, self._tentative
        outbox, self._outbox = self._outbox, []
        self.forget()
        if was_tentative:
            self._turns.dismiss_barge_in()
        elif was_talking:
            for window in outbox:
                await self._turns.send_audio(window)
            await self._turns.end_turn()

    def forget(self) -> None:
        """Drop everything heard so far."""
        self._endpointer.reset()
        self._model.reset()
        self._partial.clear()
        self._recent.clear()
        self._outbox.clear()
        self._tentative = False

    async def _judge(self, window: bytes) -> None:
        self._recent.append(window)
        probability = self._model.probability(window)
        edge = self._endpointer.feed(probability)
        if edge is Edge.ONSET:
            self._outbox = [*self._recent]
            self._start(self._turns.voice_onset())
        elif self.talking or edge is Edge.END:
            self._outbox.append(window)
            if probability >= self._voiced:
                self._spoken_s += WINDOW_S
        else:
            return
        self._recent.clear()
        if self._tentative and not await self._settle(edge):
            return
        for held in self._outbox:
            await self._turns.send_audio(held)
        self._outbox.clear()
        if edge is Edge.END:
            await self._turns.end_turn()

    def _start(self, onset: Onset) -> None:
        self._tentative = onset is Onset.OVER_AURA
        self._spoken_s = self._onset_s
        self._mic = sum(heard for heard, _ in self._energy)
        self._kept = sum(kept for _, kept in self._energy)

    async def _settle(self, edge: Edge | None) -> bool:
        """Is the speech over AURA now the user's? False: keep holding it, or it was not."""
        if edge is Edge.END:  # over before it was confirmed: AURA's echo, or a cough
            self._tentative = False
            self._outbox.clear()
            self._turns.dismiss_barge_in()
            return False
        rule = self._rule
        clear = self._spoken_s >= rule.short_s and _db(self._kept, self._mic) >= rule.kept_db
        if not (clear or self._spoken_s >= rule.long_s):
            return False
        self._tentative = False
        self._turns.confirm_barge_in()
        return True


def _energy(pcm: bytes) -> float:
    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float64)
    return float(np.dot(samples, samples))


def _db(part: float, whole: float) -> float:
    """`part` relative to `whole`; 0 dB when there was nothing to measure."""
    if whole <= 0:
        return 0.0
    return 10 * math.log10(max(part, 1e-9) / whole)
