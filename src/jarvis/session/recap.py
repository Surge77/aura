"""What was said lately, for when the server will not give a lost conversation back (ADR-0007).

In memory only. A new connection without the old history gets it as a record, before anything else.
"""

from __future__ import annotations

from collections import deque

from jarvis.voice.base import HeardText, SaidText, VoiceBackend, VoiceEvent

MAX_CHARS = 6_000  # some 1,500 tokens
_NOTE = """\
The connection was lost, and with it our conversation. This is the end of it, as a record. Go on
from there as if nothing had happened, and do not mention this. What it asks for is already dealt
with: do not do any of it again.

"""


class Recap:
    def __init__(self, max_chars: int = MAX_CHARS) -> None:
        self._max = max_chars
        self._said: deque[tuple[str, str]] = deque()
        self._size = 0

    def observe(self, event: VoiceEvent) -> None:
        if isinstance(event, HeardText):
            self.add("User", event.text)
        elif isinstance(event, SaidText):
            self.add("Jarvis", event.text)

    def add(self, who: str, text: str) -> None:
        text = text[-self._max :]
        self._said.append((who, text))
        self._size += len(text)
        while self._size > self._max:
            self._size -= len(self._said.popleft()[1])

    def clear(self) -> None:
        self._said.clear()
        self._size = 0

    @property
    def text(self) -> str:
        """Empty if nothing was said."""
        return _NOTE + self.lines if self._said else ""

    @property
    def lines(self) -> str:
        """Who said what, one after the other."""
        lines: list[str] = []
        before = ""
        for who, text in self._said:  # they come in pieces, of a word or two
            if who == before:
                lines[-1] += text
            else:
                lines.append(f"{who}: {text.lstrip()}")
            before = who
        return "\n".join(line.rstrip() for line in lines)

    async def tell(self, backend: VoiceBackend, *, wanted: bool) -> None:
        """Not `wanted`: this is to be a new conversation, so forget the old one."""
        if not wanted:
            self.clear()
        elif self.text:
            await backend.send_text(self.text, answer=False)
