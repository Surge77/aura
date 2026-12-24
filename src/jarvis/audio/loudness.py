"""Tells the user's voice from other voices in the room by how loud it is (ADR-0023).

The speech detector finds speech, not the user: people talking across the room interrupt Jarvis, and
keep a turn open after the user has finished. The user sits closest to the microphone, so there are
two checks:

- within an utterance, speech much quieter than its loudest moment is somebody else's, and counts
  as silence;
- over Jarvis's voice, speech much quieter than the user usually is does not interrupt. How loud
  they usually are comes from their latest turns that the server made out words in.

Neither helps against a voice as close and loud as the user's. The talk key still does.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from statistics import median

import numpy as np

SILENCE_DB = -10.0  # a window of digital zeros


@dataclass(frozen=True)
class LoudnessRule:
    """Tuned by replaying four out-loud runs (2026-12-21 and 22), one with people in the room."""

    below_user_db: float = 10.0
    below_peak_db: float = 15.0
    hold_windows: int = 5  # 160 ms: soft consonants between vowels are still the same voice
    judged_windows: int = 19  # 0.6 s: who is talking now, not who was when it started
    learn_windows: int = 12  # 0.4 s of speech, or it says too little about the speaker
    remembered: int = 5  # turns


class Loudness:
    def __init__(self, rule: LoudnessRule | None = None) -> None:
        self._rule = rule or LoudnessRule()
        self._recent: deque[float] = deque(maxlen=self._rule.hold_windows)
        self._utterance: list[float] = []  # levels of this utterance's speech
        self._last_turn: float | None = None  # waiting to hear whether it was understood
        self._learned: deque[float] = deque(maxlen=self._rule.remembered)

    @property
    def user_db(self) -> float | None:
        """How loud the user usually is; None until a turn of theirs was understood."""
        return median(self._learned) if self._learned else None

    def passes(self, level: float, *, speech: bool, talking: bool) -> bool:
        """Can this window belong to the utterance under way? `level` is its level in dB."""
        self._recent.append(level)
        if not speech:
            if not talking:
                self._utterance.clear()  # a blip, not the start of anything
            return True
        held = max(self._recent)
        loudest = max(self._utterance, default=held)
        if talking and held < loudest - self._rule.below_peak_db:
            return False
        self._utterance.append(held)
        return True

    def like_user(self) -> bool:
        """Is whoever is talking now about as loud as the user? True while that is unknown."""
        user = self.user_db
        if user is None or not self._utterance:
            return True
        now = median(self._utterance[-self._rule.judged_windows :])
        return now >= user - self._rule.below_user_db

    def turn_over(self) -> None:
        """The utterance went to the server as a turn: remember its level until we know more."""
        enough = len(self._utterance) >= self._rule.learn_windows
        self._last_turn = median(self._utterance) if enough else None

    def understood(self) -> None:
        """The server made out words in that turn, so it was somebody talking to Jarvis."""
        if self._last_turn is not None:
            self._learned.append(self._last_turn)
            self._last_turn = None

    def reset(self) -> None:
        """Forget the utterance under way, not the user."""
        self._recent.clear()
        self._utterance.clear()


def level_db(window: bytes) -> float:
    samples = np.frombuffer(window, dtype=np.int16).astype(np.float64)
    power = float(np.dot(samples, samples)) / max(1, len(samples))
    return 10 * math.log10(power) if power > 0.1 else SILENCE_DB
