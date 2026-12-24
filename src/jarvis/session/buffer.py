"""What the user sends while no connection is ready, kept in order (ADR-0014).

Audio is capped (15 s by default): past the cap the oldest audio is dropped and counted, so a
long outage costs the start of an utterance rather than unbounded memory. Turn ends and whole
turns are never dropped, because losing one would leave the model waiting forever.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import Literal

from jarvis.voice.base import IN_RATE, Picture, VoiceBackend

BYTES_PER_SECOND = IN_RATE * 2  # 16-bit mono


@dataclass(frozen=True)
class Pending:
    kind: Literal["audio", "end_turn", "turn", "text"]  # "turn": spoken, whole, with a note
    audio: bytes = b""
    text: str = ""
    picture: Picture | None = None  # what these words are about: they are sent, or not, as one
    batch: int = 0  # of the picture: see InputBuffer.forget_pictures

    @property
    def wants_answer(self) -> bool:
        return self.kind in ("end_turn", "turn", "text")

    async def send_to(self, backend: VoiceBackend) -> None:
        if self.picture is not None:
            await backend.send_picture(self.picture)
        match self.kind:
            case "audio":
                await backend.send_audio(self.audio)
            case "end_turn":
                await backend.end_turn()
            case "turn":
                await backend.send_turn(self.audio, self.text)
            case "text":
                await backend.send_text(self.text)


class InputBuffer:
    def __init__(self, max_audio_s: float = 15.0) -> None:
        self._items: deque[Pending] = deque()
        self._max_audio_bytes = int(max_audio_s * BYTES_PER_SECOND)
        self._audio_bytes = 0
        self.dropped_audio_bytes = 0
        self.batch = 0  # pictures of an earlier one are not wanted any more

    def __len__(self) -> int:
        return len(self._items)

    def forget_pictures(self) -> None:
        """The user moved on. Also covers one that is being sent now, should that fail."""
        self.batch += 1
        self._items = deque(self._wanted(item) for item in self._items)

    def _wanted(self, item: Pending) -> Pending:
        old = item.picture is not None and item.batch != self.batch
        return replace(item, picture=None) if old else item

    def add(self, item: Pending) -> None:
        self._items.append(self._wanted(item))
        self._audio_bytes += len(item.audio)
        self._trim()

    def _trim(self) -> None:
        while self._audio_bytes > self._max_audio_bytes and self._drop_oldest_audio():
            pass

    def _drop_oldest_audio(self) -> bool:
        for i, item in enumerate(self._items):
            if item.kind == "audio":
                del self._items[i]
                self._audio_bytes -= len(item.audio)
                self.dropped_audio_bytes += len(item.audio)
                self._hand_on_picture(item, i)
                return True
        return False

    def _hand_on_picture(self, dropped: Pending, i: int) -> None:
        """To the rest of the same utterance, if any is left: it goes out only with words."""
        if dropped.picture is None or i >= len(self._items):
            return
        rest = self._items[i]
        if rest.kind == "audio" and rest.picture is None:
            self._items[i] = replace(rest, picture=dropped.picture, batch=dropped.batch)

    async def replay(self, deliver: Callable[[Pending], Awaitable[None]]) -> None:
        """Send everything in order. Input arriving meanwhile joins the end."""
        while len(self):
            item = self.pop()
            try:
                await deliver(item)
            except BaseException:
                self.push_back(item)
                raise

    def pop(self) -> Pending:
        item = self._items.popleft()
        self._audio_bytes -= len(item.audio)
        return item

    def push_back(self, item: Pending) -> None:
        """Return an item that failed to send to the front, so order is kept on the next try."""
        self._items.appendleft(self._wanted(item))
        self._audio_bytes += len(item.audio)
        self._trim()  # more audio may have arrived while this item was being sent
