"""What there is to see at any moment, without a toolkit: the display only draws it (ADR-0035).

The session tells it things on the event loop. Each change gives a new `View`, which never changes
afterwards, so it can go to the thread of the display as it is.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from itertools import count
from typing import Protocol

from jarvis.confirm import Card, Request, Verdict
from jarvis.console import VERDICTS, visible
from jarvis.session.ports import Observer, State

MAX_CAPTION = 4_000  # characters; then the older quarter goes
_SPACES = re.compile(r"\s+")


@dataclass(frozen=True)
class Asked:
    """The open request for the user's key."""

    number: int  # a click says which one it is for
    lines: tuple[str, ...]  # all of it, hidden characters written out
    after_reading: bool
    until: float  # time.monotonic()


@dataclass(frozen=True)
class Said:
    text: str
    at: float  # when Jarvis's voice gets there: the words arrive long before


@dataclass(frozen=True)
class View:
    state: State = State.IDLE
    user: str = ""
    jarvis: tuple[Said, ...] = ()
    notice: str = ""
    asked: Asked | None = None

    def heard(self, now: float) -> str:
        """What Jarvis has said so far."""
        return "".join(said.text for said in self.jarvis if said.at <= now).lstrip()


@dataclass(frozen=True)
class Controls:
    """What the display can ask of Jarvis, from any thread."""

    talk: Callable[[], None]  # like the talk key
    decide: Callable[[int, bool], None]  # the number of the request, and whether it may be done
    quit: Callable[[], None]
    level_db: Callable[[], float]  # of whoever is talking
    talk_key: str
    approve_key: str
    deny_key: str
    by_voice: Callable[[], bool] = lambda: False  # whether "hey jarvis" starts one, right now


class Watching:
    """An Observer and a Card that keeps one `View` up to date."""

    def __init__(
        self,
        show: Callable[[View], None],
        ready: Callable[[Controls], None] = lambda _: None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.ready = ready  # called once Jarvis can be controlled
        self.unplayed_s: Callable[[], float] = lambda: 0.0  # of Jarvis's speech
        self._show = show
        self._clock = clock
        self._numbers = count(1)
        self._new_turn = True
        self.view = View()

    def asks(self, number: int) -> bool:
        """Whether this request is still the open one. On the event loop."""
        return self.view.asked is not None and self.view.asked.number == number

    def on_state(self, state: State) -> None:
        if state is State.LISTENING:
            # What was said stays until there is something new: the user may still be reading. But
            # an answer that was interrupted ends where the voice did.
            self._new_turn = True
            now = self._clock()
            heard = tuple(said for said in self.view.jarvis if said.at <= now)
            self._set(replace(self.view, state=state, jarvis=heard))
        else:
            self._set(replace(self.view, state=state))

    def on_caption(self, who: str, text: str) -> None:
        # Within a turn the words of the two can arrive mixed: the user's are often late.
        view = replace(self.view, user="", jarvis=(), notice="") if self._new_turn else self.view
        self._new_turn = False
        text = visible(_SPACES.sub(" ", text))
        if who == "user":
            self._set(replace(view, user=(view.user + text)[-MAX_CAPTION:]))
        else:
            said = Said(text, self._clock() + self.unplayed_s())
            self._set(replace(view, jarvis=_not_too_long((*view.jarvis, said))))

    def on_notice(self, text: str) -> None:
        self._set(replace(self.view, notice=visible(text)))

    def on_request(self, request: Request, timeout_s: float) -> None:
        lines = tuple(visible(line) for line in request.shown.split("\n"))
        until = self._clock() + timeout_s
        asked = Asked(next(self._numbers), lines, request.after_reading, until)
        self._set(replace(self.view, asked=asked))

    def on_verdict(self, verdict: Verdict) -> None:
        self._set(replace(self.view, asked=None, notice=VERDICTS[verdict]))

    def _set(self, view: View) -> None:
        if view != self.view:
            self.view = view
            self._show(view)


class Place(Observer, Card, Protocol):
    """Where all of it can be shown."""


class Everywhere:
    """Shows everything in several places. The first one is the console, which always works."""

    def __init__(self, *places: Place) -> None:
        self._places = places

    def on_state(self, state: State) -> None:
        for place in self._places:
            place.on_state(state)

    def on_caption(self, who: str, text: str) -> None:
        for place in self._places:
            place.on_caption(who, text)

    def on_notice(self, text: str) -> None:
        for place in self._places:
            place.on_notice(text)

    def on_request(self, request: Request, timeout_s: float) -> None:
        for place in self._places:
            place.on_request(request, timeout_s)

    def on_verdict(self, verdict: Verdict) -> None:
        for place in self._places:
            place.on_verdict(verdict)


def _not_too_long(said: tuple[Said, ...]) -> tuple[Said, ...]:
    """Cut rarely and by much: each cut moves the lines on the screen."""
    length = sum(len(part.text) for part in said)
    if length <= MAX_CAPTION:
        return said
    kept = list(said)
    while length > MAX_CAPTION * 3 // 4:
        length -= len(kept.pop(0).text)
    return tuple(kept)
