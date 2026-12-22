"""The picture of the user's screen, from the look key to the model (ADR-0029).

It leaves the machine only together with the user's words: until they speak it waits here, and if
they never do it is dropped. What is on a screen can be written by anybody, so for as long as the
model is answering it, what it asks for is treated like the idea of a file it has read.
"""

from __future__ import annotations

from collections.abc import Callable

from aura.session.link import Link
from aura.voice.base import Picture


class Sight:
    def __init__(self, link: Link, understood: Callable[[], int]) -> None:
        self._link = link
        self._understood = understood  # counts the user's words the server made out
        self._waiting: Picture | None = None
        self._sent_at: int | None = None  # that count when the last picture went out

    def in_play(self) -> bool:
        """The model saw the screen, and the user has asked nothing new since."""
        return self._sent_at is not None

    def show(self, picture: Picture) -> None:
        self._waiting = picture  # a newer one replaces it

    def drop(self) -> None:
        """The key: whatever was waiting belongs to a question that never came."""
        self._waiting = None
        self.next_turn()

    def next_turn(self) -> None:
        """The user starts to speak. If nothing was made out since the picture (a cough took it
        along), the question it belongs to is only coming now."""
        if self._sent_at is not None and self._understood() > self._sent_at:
            self._sent_at = None

    async def send(self, picture: Picture | None = None, *, typed: bool = False) -> None:
        """Call right before the user's words go out."""
        if typed:  # nothing to make out: it is a new question
            self._sent_at = None
        picture, self._waiting = picture or self._waiting, None
        if picture is not None:
            self._sent_at = self._understood()
            await self._link.send_picture(picture)
