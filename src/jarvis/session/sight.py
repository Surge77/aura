"""The picture of the user's screen, from the look key to the model (ADR-0029).

It leaves the machine only together with the user's words: until they speak it waits here, and if
they never do it is dropped. What is on a screen can be written by anybody, so for as long as the
model is answering it, what it asks for is treated like the idea of a file it has read.
"""

from __future__ import annotations

from collections.abc import Callable

from jarvis.session.link import Link
from jarvis.voice.base import Picture


class Sight:
    def __init__(self, link: Link, understood: Callable[[], int]) -> None:
        self._link = link
        self._understood = understood  # counts the user's words the server made out
        self._waiting: Picture | None = None
        self.moment = 0  # changes when what the user was saying, or listening, is over
        self._sent_at: int | None = None  # that count when the last picture went out

    def in_play(self) -> bool:
        """The model saw the screen, and the user has asked nothing new since."""
        return self._sent_at is not None

    def show(self, picture: Picture) -> None:
        self._waiting = picture  # a newer one replaces it

    def take(self) -> Picture | None:
        """The picture that belongs to what the user is saying now."""
        picture, self._waiting = self._waiting, None
        return picture

    def drop(self) -> None:
        """The key: whatever was waiting, here or for a connection, belongs to the past."""
        self.discard()
        self._link.buffer.forget_pictures()
        self.next_turn()

    def next_turn(self) -> None:
        """The user starts to speak. If nothing was made out since the picture (a cough took it
        along), the question it belongs to is only coming now."""
        if self._sent_at is not None and self._understood() > self._sent_at:
            self._forget()

    def _forget(self) -> None:
        """Not while the answer about the picture has yet to start: it cannot be muted, and would
        act with the freedom of the next question. That one then stays restricted as well."""
        if not self._link.activity.awaited:
            self._sent_at = None

    def discard(self) -> None:
        """The words it was meant for are over, and it came too late to go with them."""
        self._waiting = None
        self.moment += 1

    def goes_out(self, picture: Picture | None, *, typed: bool = False) -> Picture | None:
        """Call right before the user's words are sent, with the picture that goes with them."""
        if typed:  # nothing to make out: it is a new question
            self._forget()
        if picture is not None:
            self._sent_at = self._understood()
        return picture
