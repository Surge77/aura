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
        self._called_tool = False  # this model turn asked for a tool: its answer comes later

    @property
    def owed(self) -> bool:
        """The server has something to answer and has not started, or not finished, yet."""
        return self._answer_due is not None and self._clock() < self._answer_due

    @property
    def busy(self) -> bool:
        return self.generating or self._user_talking or self.owed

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
            self._called_tool = self._called_tool or isinstance(event, ToolCall)
        elif isinstance(event, TurnComplete):
            # Not after a tool call: the spoken answer follows the result, in a turn of its own.
            # Not after nothing: that closes an interrupted turn, and the answer is still owed.
            if self.generating and not self._called_tool:
                self._answer_due = None
            self.generating = self._called_tool = False
            # The model answered, so the user's turn is over even if no end_turn was sent.
            self._user_talking = False
        elif isinstance(event, Interrupted):
            self.generating = self._called_tool = False

    def connection_lost(self) -> None:
        """The model's side is gone with the connection; the user may well still be talking."""
        self.generating = self._called_tool = False
        self._answer_due = None
