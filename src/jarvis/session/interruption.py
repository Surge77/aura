"""What the user says over Jarvis, on its way to the server as one whole turn (ADR-0023).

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

from jarvis.session.link import Link
from jarvis.session.settings import SessionSettings
from jarvis.session.sight import Sight
from jarvis.voice.base import Picture

_POLL_S = 0.02
_QUOTED_CHARS = 200  # the end of what was heard is enough to find the place


class Interruption:
    def __init__(
        self, link: Link, on_send: Callable[[], None], sight: Sight, settings: SessionSettings
    ) -> None:
        self._link = link
        self._knows_voice = settings.knows_voice
        self._sight = sight
        self._on_send = on_send  # called just before the turn goes out
        self._waiting: list[tuple[bytes, Picture | None]] = []
        self._task: asyncio.Task[None] | None = None
        self._speaking = False
        self._heard = ""
        self.said = ""  # since the user's last turn, as captions and as bytes of audio
        self.voiced = 0

    @property
    def open(self) -> bool:
        """The user has taken the floor and the server does not know yet."""
        return self._speaking or bool(self._waiting)

    def begin(self, unplayed: int) -> None:
        """The user takes the floor with `unplayed` bytes of the answer still in the queue."""
        if not self.open:
            self._heard = heard_part(self.said, self.voiced, unplayed)
        self._speaking = True

    def forget_answer(self) -> None:
        self.said, self.voiced, self._heard = "", 0, ""

    def finish(self, pcm: bytes) -> None:
        """The user stopped talking: send it, as soon as the server can take it."""
        self._speaking = False
        self._waiting.append((pcm, self._sight.take()))  # not a later one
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
            pcm, picture = self._waiting.pop(0)
            note = note_for(self._heard, knows_voice=self._knows_voice)
            self.forget_answer()
            self._on_send()
            await self._link.send_turn(pcm, note, self._sight.goes_out(picture))


def heard_part(said: str, voiced: int, unplayed: int) -> str:
    """The words the user can have heard: the server runs about a second ahead of the speaker.

    Captions carry no times, so the words are taken to be spread evenly over the audio.
    """
    if unplayed <= 0 or voiced <= 0:
        return said
    played = max(0.0, 1 - unplayed / voiced)
    return said[: int(len(said) * played)].rpartition(" ")[0]


def note_for(heard: str, *, knows_voice: bool = False) -> str:
    """Read after the speech. The wording matters (ADR-0023): a softer one made the model carry on
    over the user's questions, and without any it sometimes answered other people. `knows_voice`:
    it was checked that it is the user's (ADR-0045)."""
    heard = heard.strip()[-_QUOTED_CHARS:]
    when = "over your answer" if heard else "before the user heard any of your answer"
    back = (
        f'go on with the old answer from: "{heard}"'
        if heard
        else "give the old answer from the start"
    )
    if knows_voice:
        return (
            f"[The user said that, {when}. Answer it now and drop the old answer. Only if there is "
            f"nothing to answer, {back}.]"
        )
    return (
        f"[That was said {when}. If it was a question, a request or the rest of one, answer it now "
        f"and drop the old answer. Only if it was people talking to each other, {back}.]"
    )
