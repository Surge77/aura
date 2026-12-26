"""Listens for the user and sends only their speech to the session (ADR-0019, ADR-0022).

Frames arrive every 10 ms, are cleaned of Jarvis's own voice, and are judged in 32 ms windows.
Nothing leaves the machine until speech starts; then the moments before it are sent too, because
a word's first consonant is usually over before any detector is sure.

Over Jarvis's voice, speech is held back until it is over, then sent whole if it was the user's
(ADR-0023). Two things tell: echo the canceller missed also sounds like speech to the detector,
but the canceller removed most of its energy; and other people are quieter than the user.

If Jarvis knows the user's voice, all speech is held back until it is sure whose it is, and other
people's never leaves this machine (ADR-0045).
"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

import numpy as np

from jarvis.audio.echo import MIC_FRAME_BYTES, Cleaner
from jarvis.audio.loudness import Loudness, level_db
from jarvis.audio.vad import WINDOW_BYTES, WINDOW_S, Edge, Endpointer, SpeechModel, VadSettings
from jarvis.audio.whose import Whose
from jarvis.session.ports import Onset

PRE_ROLL_S = 0.3
LEAD_OVER_JARVIS_S = 1.0  # the canceller garbles first words, so the detector fires late
AFTER_NAME_S = 0.25  # more speech than the end of the name itself
MAX_HELD_S = 30.0  # a room that never goes quiet: keep the latest speech
STRANGERS_S = 3.0  # of somebody else's speech, kept in case the user is joining in
_LOOK_BACK_FRAMES = 10  # 100 ms of energy before the onset counts towards the barge-in


class Turns(Protocol):
    """The part of the session that takes the user's speech."""

    @property
    def understood(self) -> int:
        """Counts up whenever the server makes out words in a turn."""
        ...

    def voice_onset(self, *, sure: bool = True) -> Onset: ...

    def confirm_barge_in(self) -> None: ...

    def dismiss_barge_in(self) -> None: ...

    def finish_barge_in(self, pcm: bytes) -> None: ...

    async def send_audio(self, pcm: bytes) -> None: ...

    async def end_turn(self) -> None: ...


@dataclass(frozen=True)
class BargeInRule:
    """When speech over Jarvis is the user's. Out-loud bench, 2026-12-21: strays (echo residue)
    kept -10 to -23 dB of the microphone's energy and lasted under 0.5 s; spoken interruptions
    kept -1 to -6 dB."""

    short_s: float = 0.25  # enough for "stop", if a settled canceller left most of it
    kept_db: float = -8.0
    long_s: float = 0.6  # this much speech is not echo, whatever the canceller did


class Ears:
    def __init__(
        self,
        turns: Turns,
        cleaner: Cleaner,
        model: SpeechModel,
        endpointer: Endpointer | None = None,
        rule: BargeInRule | None = None,
        loudness: Loudness | None = None,
        whose: Whose | None = None,  # None: whoever talks is the user
    ) -> None:
        self._turns = turns
        self._cleaner = cleaner
        self._model = model
        self._endpointer = endpointer or Endpointer()
        self._rule = rule or BargeInRule()
        self._loudness = loudness or Loudness()
        self._whose = whose
        self._vad = VadSettings()
        self._partial = bytearray()
        self._recent: deque[bytes] = deque(maxlen=round(LEAD_OVER_JARVIS_S / WINDOW_S))
        self._held: deque[bytes] = deque(maxlen=round(MAX_HELD_S / WINDOW_S))  # not sent yet
        self._energy: deque[tuple[float, float]] = deque(maxlen=_LOOK_BACK_FRAMES)
        self._over_jarvis = False
        self._passed = False  # over Jarvis, and not its echo
        self._confirmed = False  # and the user's
        self._unsure = False  # not over Jarvis, and maybe not the user's
        self._understood = turns.understood
        self._spoken_s = 0.0
        self._after_name_s = 0.0  # speech since the wake word
        self._mic = self._kept = 0.0  # energy since the onset over Jarvis: heard, and left by echo

    @property
    def talking(self) -> bool:
        return self._endpointer.talking

    @property
    def has_turn(self) -> bool:
        """Somebody is talking, and Jarvis takes it for the user's turn."""
        if self._unsure and self._whose is not None and self._whose.no:
            return False
        return self.talking and (self._confirmed or not self._over_jarvis)

    @property
    def level_db(self) -> float:
        """How loud the microphone is right now, without Jarvis's own voice. From any thread."""
        kept = self._energy[-1][1] if self._energy else 0.0
        return 10 * math.log10(max(0.1, kept * 2 / MIC_FRAME_BYTES))

    async def hear(self, frame: bytes) -> None:
        """One 10 ms microphone frame."""
        clean = self._cleaner.clean(frame)
        if clean is None:  # half-duplex, and Jarvis has the floor
            await self.finish()
            return
        energy = (_energy(frame), _energy(clean))
        self._energy.append(energy)
        if self._over_jarvis:
            self._mic += energy[0]
            self._kept += energy[1]
        self._partial += clean
        while len(self._partial) >= WINDOW_BYTES:
            window = bytes(self._partial[:WINDOW_BYTES])
            del self._partial[:WINDOW_BYTES]
            await self._judge(window)

    async def finish(self) -> None:
        """Stop listening to this utterance, ending the turn if one was under way."""
        if self._over_jarvis:
            self._let_go()
        elif self.talking and await self._take(Edge.END):
            await self._end_turn()
        self.forget()

    def use(self, cleaner: Cleaner) -> None:
        """Other devices."""
        self._cleaner = cleaner

    def start_over(self) -> None:
        """A new conversation."""
        self.forget()
        self._cleaner.start_over()
        if self._whose is not None:
            self._whose.start_over()

    async def called(self, frames: Sequence[bytes]) -> None:
        """It begins with the wake word, which is in these frames. The question may come after a
        pause: until there is more than the name, the turn is not over so soon."""
        self._endpointer.patient = True
        self._after_name_s = -math.inf  # what is handed over here is not counted
        for frame in frames:
            await self.hear(frame)
        self._after_name_s = 0.0

    def forget(self) -> None:
        """Drop everything heard so far."""
        self._endpointer.reset()
        self._model.reset()
        self._loudness.reset()
        self._partial.clear()
        self._recent.clear()
        self._held.clear()
        self._over_jarvis = self._confirmed = self._unsure = False

    async def called_by_user(self, frames: Sequence[bytes]) -> bool:
        """Whether it may be the user who says the wake word in these frames."""
        return self._whose is None or await self._whose.called(b"".join(frames))

    async def _judge(self, window: bytes) -> None:
        self._recent.append(window)
        probability = self._model.probability(window)
        speech = probability >= self._vad.stop_probability
        if not self._loudness.passes(level_db(window), speech=speech, talking=self.talking):
            probability = 0.0  # somebody else, farther away
        edge = self._endpointer.feed(probability)
        if edge is Edge.ONSET:
            self._start(self._turns.voice_onset(sure=self._whose is None))
            heard = [*self._recent]
            if not self._over_jarvis:
                heard = heard[-round(PRE_ROLL_S / WINDOW_S) :]
        elif self.talking or edge is Edge.END:
            heard = [window]
            if probability >= self._vad.start_probability:
                self._spoken_s += WINDOW_S
                self._after_name_s += WINDOW_S
                if self._after_name_s >= AFTER_NAME_S:
                    self._endpointer.patient = False
        else:
            return
        self._recent.clear()
        if self._whose is not None:
            self._whose.hear(heard, speech=probability >= self._vad.start_probability)
        self._held.extend(heard)
        if self._over_jarvis:
            await self._weigh(edge)
        elif await self._take(edge) and edge is Edge.END:
            await self._end_turn()

    async def _take(self, edge: Edge | None) -> bool:
        """Send what is held back, if it is the user's as far as can be told."""
        if self._unsure and self._whose is not None:
            if not await self._whose.users(over=edge is Edge.END):
                if edge is Edge.END:
                    self._drop()
                elif self._whose.no:
                    while len(self._held) > round(STRANGERS_S / WINDOW_S):
                        self._held.popleft()
                return False
            self._unsure = False
            if self._turns.voice_onset() is Onset.OVER_JARVIS:  # it has begun to talk meanwhile
                self._over_jarvis = self._confirmed = True
                self._turns.confirm_barge_in()
                if edge is Edge.END:
                    self._let_go()
                return False
        for part in self._held:
            await self._turns.send_audio(part)
        self._held.clear()
        return True

    def _drop(self) -> None:
        """Somebody else's."""
        self._held.clear()
        self._unsure = False
        self._turns.dismiss_barge_in()

    def _start(self, onset: Onset) -> None:
        self._learn()
        self._over_jarvis, self._passed = onset is Onset.OVER_JARVIS, False
        self._unsure = onset is Onset.UNSURE
        if self._whose is not None:
            self._whose.start()
        self._spoken_s = self._vad.onset_s
        self._mic = sum(heard for heard, _ in self._energy)
        self._kept = sum(kept for _, kept in self._energy)

    def _learn(self) -> None:
        if self._turns.understood != self._understood:
            self._understood = self._turns.understood
            self._loudness.understood()

    async def _end_turn(self) -> None:
        self._loudness.turn_over()
        self._understood = self._turns.understood  # what comes next is about this turn
        await self._turns.end_turn()

    async def _weigh(self, edge: Edge | None) -> None:
        """Is the speech over Jarvis the user's, and is it over?"""
        self._passed = self._passed or (edge is not Edge.END and self._is_user())
        if self._passed and not self._confirmed and await self._known(edge):
            self._confirmed = True
            self._turns.confirm_barge_in()
        if edge is Edge.END:
            self._let_go()

    async def _known(self, edge: Edge | None) -> bool:
        return self._whose is None or await self._whose.users(over=edge is Edge.END)

    def _is_user(self) -> bool:
        rule = self._rule
        clear = (
            self._cleaner.settled
            and self._spoken_s >= rule.short_s
            and _db(self._kept, self._mic) >= rule.kept_db
        )
        return (clear or self._spoken_s >= rule.long_s) and self._loudness.like_user()

    def _let_go(self) -> None:
        """The speech over Jarvis is over: send it, or drop it if it was never the user's."""
        said, confirmed = b"".join(self._held), self._confirmed
        self._held.clear()
        self._over_jarvis = self._confirmed = False
        if confirmed:
            self._turns.finish_barge_in(said)
        else:  # Jarvis's echo, a cough, or somebody else
            self._turns.dismiss_barge_in()


def _energy(pcm: bytes) -> float:
    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float64)
    return float(np.dot(samples, samples))


def _db(part: float, whole: float) -> float:
    """`part` relative to `whole`; 0 dB when there was nothing to measure."""
    if whole <= 0:
        return 0.0
    return 10 * math.log10(max(part, 1e-9) / whole)
