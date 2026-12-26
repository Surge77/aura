"""A turn the server made nothing of gets a second try, as one whole turn (ADR-0026).

Quiet speech streamed live is often dropped without a transcript or an answer, and Jarvis used to
stay silent. The same recording sent as a complete turn is mostly understood, and when it is not,
the model says so.

People talking in the room look the same from here. So Jarvis says "I didn't catch that" at most
twice in a row: a user would have come closer by then, a room would go on for ever.
"""

from __future__ import annotations

import asyncio
import re
from collections import deque
from collections.abc import Callable

from jarvis.session.events import LinkState
from jarvis.session.link import Link
from jarvis.voice.base import AudioOut, HeardText, SaidText, ToolCall

MAX_APOLOGIES = 2
_MAX_BYTES = 30 * 16_000 * 2  # half a minute: the latest is what counts
_POLL_S = 0.02

NOTE = (
    "[This was too quiet to make out the first time. If you understand it now, answer it. If "
    "somebody is speaking to you but you cannot make out what they want, say only that you did "
    "not catch that and ask them to say it again. If it is just noise, or people talking to each "
    "other, say nothing at all.]"
)
# After the wake word: the name alone is short, and the server misses it every other time.
CALLED = (
    '[The user has just called you: this begins with your name, "Jarvis". If nothing follows the '
    'name, say only "Yes?". If something does, answer it, or if you cannot make it out, say only '
    "that you did not catch that and ask them to say it again.]"
)
# In the words the note asks for; the captions use either apostrophe.
_APOLOGY = re.compile(r"\b(?:did not|didn['\u2019]?t)\s+(?:quite\s+)?catch\b", re.IGNORECASE)


class SecondTry:
    def __init__(
        self, link: Link, allowed: Callable[[], bool], floor_taken: Callable[[], bool]
    ) -> None:
        self._link = link
        self._allowed = allowed  # does the quota cover it?
        self._floor_taken = floor_taken  # is somebody talking right now?
        self._speech: deque[bytes] = deque()
        self._size = 0
        self._waiting: asyncio.Task[None] | None = None  # not sending yet: may be cancelled
        self._tasks: set[asyncio.Task[None]] = set()
        self._answered = False  # the server has shown a sign of understanding this turn
        self._trying = False  # what the model says now answers a second try
        self._said = ""
        self._apologies = 0  # in a row
        self._called = False  # the turn under way began with the wake word

    def called(self) -> None:
        """The wake word was heard on this machine, whatever the server makes of it."""
        self._called = True

    def record(self, pcm: bytes) -> None:
        """Part of the user's turn, as it is streamed."""
        if not self._speech:
            self._answered = False
        self._speech.append(pcm)
        self._size += len(pcm)
        while self._size > _MAX_BYTES:
            self._size -= len(self._speech.popleft())

    def turn_ended(self) -> None:
        """Call once the end is on its way: the wait counts from its delivery."""
        pcm, called = b"".join(self._speech), self._called
        self.drop()
        if pcm and not self._answered and (called or self._apologies < MAX_APOLOGIES):
            again = self._watch(pcm, CALLED if called else NOTE)
            self._waiting = asyncio.create_task(again, name="second-try")
            self._tasks.add(self._waiting)
            self._waiting.add_done_callback(self._tasks.discard)

    def observe(self, event: object, *, cut_off: bool = False) -> None:
        """Any sign of an answer: the server has understood the turn. It can come before the end
        of the turn is out. `cut_off`: what the model says still belongs to an older answer."""
        if cut_off and not isinstance(event, HeardText):
            return
        if isinstance(event, HeardText):
            self._apologies = 0
        elif isinstance(event, SaidText) and self._trying:
            self._said += event.text
        if isinstance(event, HeardText | AudioOut | ToolCall):
            self._answered = True
            self._cancel()

    def drop(self) -> None:
        """A new turn, or nobody is waiting for this one."""
        self._cancel()
        if self._said:  # counted now: captions may come after the end of the answer
            self._apologies = self._apologies + 1 if _apology(self._said) else 0
        self._speech.clear()
        self._size = 0
        self._called = False
        self._trying, self._said = False, ""

    async def aclose(self) -> None:
        self.drop()
        for task in self._tasks:  # even one that is sending: the connection is going away
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    def _cancel(self) -> None:
        task, self._waiting = self._waiting, None
        if task is not None:
            task.cancel()

    async def _watch(self, pcm: bytes, note: str) -> None:
        # `preparing` lasts 1.5 s from when the turn was delivered. In 670 bench turns, 99% of
        # those that were understood showed it within 0.5 s.
        while (  # noqa: ASYNC110 - three things to wait for, none of them an event
            self._link.state is not LinkState.READY
            or self._link.activity.preparing
            or self._floor_taken()
        ):
            await asyncio.sleep(_POLL_S)
        self._waiting = None  # from here on an answer must not cut the sending short
        if self._allowed():
            self._trying = True
            await self._link.send_turn(pcm, note)


def _apology(said: str) -> bool:
    return _APOLOGY.search(said) is not None
