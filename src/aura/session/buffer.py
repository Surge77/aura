"""What the user sends while no connection is ready, kept in order (ADR-0014).

Audio is capped (15 s by default): past the cap the oldest audio is dropped and counted, so a
long outage costs the start of an utterance rather than unbounded memory. Turn ends and whole
turns are never dropped, because losing one would leave the model waiting forever.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Literal

from aura.voice.base import IN_RATE, Picture, VoiceBackend

BYTES_PER_SECOND = IN_RATE * 2  # 16-bit mono


@dataclass(frozen=True)
class Pending:
    kind: Literal[
        "audio", "end_turn", "turn", "picture", "text"
    ]  # "turn": spoken, whole, with a note
    audio: bytes = b""
    text: str = ""
    picture: Picture | None = None
    batch: int = 0  # of pictures: see InputBuffer.forget_pictures

    @property
    def wants_answer(self) -> bool:
        return self.kind in ("end_turn", "turn", "text")

    async def send_to(self, backend: VoiceBackend) -> None:
        match self.kind:
            case "audio":
                await backend.send_audio(self.audio)
            case "end_turn":
                await backend.end_turn()
            case "turn":
                await backend.send_turn(self.audio, self.text)
            case "text":
                await backend.send_text(self.text)
            case "picture":
                if self.picture is not None:
                    await backend.send_picture(self.picture)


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
        self._items = deque(item for item in self._items if item.kind != "picture")

    def _unwanted(self, item: Pending) -> bool:
        return item.kind == "picture" and item.batch != self.batch

    def add(self, item: Pending) -> None:
        if self._unwanted(item):
            return
        self._items.append(item)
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
                self._drop_picture_without_words(i)
                return True
        return False

    def _drop_picture_without_words(self, i: int) -> None:
        """A picture goes out only with what was said about it, which came right after it."""
        words_left = i < len(self._items) and self._items[i].kind == "audio"
        if not words_left and i > 0 and self._items[i - 1].kind == "picture":
            del self._items[i - 1]

    def pop(self) -> Pending:
        item = self._items.popleft()
        self._audio_bytes -= len(item.audio)
        return item

    def push_back(self, item: Pending) -> None:
        """Return an item that failed to send to the front, so order is kept on the next try."""
        if self._unwanted(item):
            return
        self._items.appendleft(item)
        self._audio_bytes += len(item.audio)
        self._trim()  # more audio may have arrived while this item was being sent
