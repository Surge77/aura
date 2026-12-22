"""What the user says over AURA, on its way to the server as one whole turn (ADR-0023).

While the server is answering it is a poor listener: streamed to it live, an interruption whose
first syllables the echo canceller damaged is often ignored, and the old answer runs on. The same
recording sent as a complete turn stops the answer and is understood. It might also be somebody
else in the room, so the server is told how much of its answer was heard, to go on from there.

One moment is worse: between the end of a turn and the start of its answer the server drops new
input altogether. An interruption that is over by then waits here for the answer to start.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable

from aura.session.link import Link

_POLL_S = 0.02
_QUOTED_CHARS = 200  # the end of what was heard is enough to find the place


class Interruption:
    def __init__(self, link: Link, on_send: Callable[[], None]) -> None:
        self._link = link
        self._on_send = on_send  # called just before the turn goes out
        self._waiting: list[bytes] = []
        self._task: asyncio.Task[None] | None = None
        self._speaking = False
        self.heard = ""  # what AURA has said since the user's last turn

    @property
    def open(self) -> bool:
        """The user has taken the floor and the server does not know yet."""
        return self._speaking or bool(self._waiting)

    def begin(self) -> None:
        self._speaking = True

    def finish(self, pcm: bytes) -> None:
        """The user stopped talking: send it, as soon as the server can take it."""
        self._speaking = False
        self._waiting.append(pcm)
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._send(), name="interruption")

    def drop(self) -> None:
        self._speaking = False
        self._waiting.clear()
        task, self._task = self._task, None
        if task is not None:
            task.cancel()

    async def aclose(self) -> None:
        task = self._task
        self.drop()
        if task is not None:
            with contextlib.suppress(asyncio.CancelledError):
                await task

    async def _send(self) -> None:
        while self._waiting:
            if self._link.activity.preparing:
                await asyncio.sleep(_POLL_S)
                continue
            pcm = self._waiting.pop(0)
            note, self.heard = note_for(self.heard), ""
            self._on_send()
            await self._link.send_turn(pcm, note)


def note_for(heard: str) -> str:
    """Read after the speech. The wording matters (ADR-0023): a softer one made the model carry on
    over the user's questions, and without any it sometimes answered other people."""
    heard = heard.strip()[-_QUOTED_CHARS:]
    when = "over your answer" if heard else "before the user heard any of your answer"
    back = (
        f'go on with the old answer from: "{heard}"'
        if heard
        else "give the old answer from the start"
    )
    return (
        f"[That was said {when}. If it was a question, a request or the rest of one, answer it now "
        f"and drop the old answer. Only if it was people talking to each other, {back}.]"
    )
