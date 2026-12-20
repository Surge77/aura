"""Is anyone mid-turn on this connection? The link does not recycle a busy one (ADR-0007)."""

from __future__ import annotations

from collections.abc import Callable

from aura.voice.base import AudioOut, Interrupted, ToolCall, TurnComplete, VoiceEvent


class TurnActivity:
    """Tracks the user's turn, the model's turn, and the gap between them.

    The gap matters: after the user finishes and before the first reply event, nothing is being
    generated or sent, yet closing the connection would lose the answer. It is bounded, because
    noise the local detector took for speech is never answered.
    """

    def __init__(self, clock: Callable[[], float], answer_wait_s: float) -> None:
        self._clock = clock
        self._answer_wait_s = answer_wait_s
        self.generating = False
        self._user_talking = False
        self._answer_due: float | None = None  # an answer is owed, until then at the latest

    @property
    def busy(self) -> bool:
        owed = self._answer_due is not None and self._clock() < self._answer_due
        return self.generating or self._user_talking or owed

    def user_talks(self) -> None:
        self._user_talking = True

    def user_finishes(self) -> None:
        self._user_talking = False

    def expect_answer(self) -> None:
        """The server now has something to answer: a finished turn or a tool result."""
        self._answer_due = self._clock() + self._answer_wait_s

    def observe(self, event: VoiceEvent) -> None:
        # Not SaidText: captions are not ordered with the turn, and one arriving after
        # turn_complete would leave the connection looking busy for good.
        if isinstance(event, AudioOut | ToolCall):
            self.generating = True
        elif isinstance(event, TurnComplete):
            if self.generating:  # else it closes an interrupted turn, and the answer is still owed
                self._answer_due = None
            self.generating = False
            # The model answered, so the user's turn is over even if no end_turn was sent.
            self._user_talking = False
        elif isinstance(event, Interrupted):
            self.generating = False

    def connection_lost(self) -> None:
        """The model's side is gone with the connection; the user may well still be talking."""
        self.generating = False
        self._answer_due = None
