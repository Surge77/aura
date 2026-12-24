"""Is anyone mid-turn on this connection? The link does not recycle a busy one (ADR-0007)."""

from __future__ import annotations

from collections.abc import Callable

from jarvis.voice.base import AudioOut, Interrupted, ToolCall, TurnComplete, VoiceEvent

_NEXT_STARTS_S = 3.0  # it goes on to its next answer at once; without one, two were given together


class TurnActivity:
    """Tracks the user's turn, the model's turn, and the gap between them.

    The gap matters: after the user finishes and before the first reply event, nothing is being
    generated or sent, yet closing the connection would lose the answer. It is bounded, because
    noise the local detector took for speech is never answered.
    """

    def __init__(
        self, clock: Callable[[], float], answer_wait_s: float, prepare_wait_s: float = 1.5
    ) -> None:
        self._clock = clock
        self._answer_wait_s = answer_wait_s
        self._prepare_wait_s = prepare_wait_s
        self._prepares_until: float | None = None
        self.generating = False
        self._unstarted = 0  # answers still to start, however long they take
        self._none_after: float | None = None  # if none has started by then, none will
        self._user_talking = False
        self._answer_due: float | None = None  # an answer is owed, until then at the latest
        self._called_tool = False  # this model turn asked for a tool: its answer comes later
        self._to_start = 0  # how many answers are owed besides the one being given

    @property
    def owed(self) -> bool:
        """The server has something to answer and has not started, or not finished, yet."""
        return self._answer_due is not None and self._clock() < self._answer_due

    @property
    def awaited(self) -> bool:
        """An answer may still start. Unlike `owed` this does not end because it takes long."""
        given_up = self._none_after is not None and self._clock() >= self._none_after
        return self._unstarted > 0 and not given_up

    @property
    def preparing(self) -> bool:
        """The answer is about to start. The server ignores what it is sent until then (spike H);
        past `prepare_wait_s` it is not preparing anything."""
        return self._prepares_until is not None and self._clock() < self._prepares_until

    @property
    def busy(self) -> bool:
        return self.generating or self._user_talking or self.owed

    @property
    def user_talking(self) -> bool:
        """The server has the start of a user turn and not yet its end."""
        return self._user_talking

    def user_talks(self) -> None:
        self._user_talking = True

    def user_finishes(self) -> None:
        self._user_talking = False

    def expect_answer(self) -> None:
        """The server now has something to answer: a finished turn or a tool result."""
        self._to_start = self._to_start + 1 if self.owed else 1
        self._unstarted = self._unstarted + 1 if self.awaited else 1
        self._none_after = None
        now = self._clock()
        self._answer_due = now + self._answer_wait_s
        self._prepares_until = now + self._prepare_wait_s

    def write_off(self) -> None:
        """Nobody is waiting for the answer any more."""
        self._answer_due = None
        self._to_start = 0

    def observe(self, event: VoiceEvent) -> None:
        # Not SaidText: captions are not ordered with the turn, and one arriving after
        # turn_complete would leave the connection looking busy for good.
        if isinstance(event, AudioOut | ToolCall):
            if not self.generating:  # else it is the rest of an older one
                self._to_start = max(0, self._to_start - 1)
                self._unstarted = max(0, self._unstarted - 1)
                self._none_after = None
            self.generating = True
            self._prepares_until = None
            self._called_tool = self._called_tool or isinstance(event, ToolCall)
        elif isinstance(event, TurnComplete):
            # Not after a tool call: the spoken answer follows the result, in a turn of its own.
            # Not after nothing: that closes an interrupted turn, and the answer is still owed.
            # Not if more came while it was speaking: "press the key", then what became of it. Those
            # are answered one by one, and a reconnect in between would lose the rest.
            if self.generating and not self._called_tool:
                more = self._to_start > 0
                self._none_after = self._clock() + _NEXT_STARTS_S
                self._answer_due = self._none_after if more else None
            self.generating = self._called_tool = False
            # The model answered, so the user's turn is over even if no end_turn was sent.
            self._user_talking = False
        elif isinstance(event, Interrupted):
            self.generating = self._called_tool = False
            self._to_start = min(self._to_start, 1)  # only the question that did it

    def connection_lost(self) -> None:
        """The model's side is gone with the connection; the user may well still be talking."""
        self.generating = self._called_tool = False
        self._to_start = self._unstarted = 0
        self._answer_due = self._prepares_until = None
