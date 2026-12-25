"""The voice backend seam: what the session needs from a speech-to-speech model.

Only `gemini_live.py` implements this against a real service; `fake.py` implements it for tests.
Events are plain frozen dataclasses so the session never sees a vendor type (ADR-0002).
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Protocol

IN_RATE = 16_000
"""Microphone audio sent to the backend: 16-bit mono PCM at this rate."""

OUT_RATE = 24_000
"""Speech received from the backend: 16-bit mono PCM at this rate."""


@dataclass(frozen=True)
class AudioOut:
    """A chunk of the model's speech."""

    pcm: bytes


@dataclass(frozen=True)
class SaidText:
    """Transcription of what the model is saying."""

    text: str


@dataclass(frozen=True)
class HeardText:
    """Transcription of what the model heard the user say."""

    text: str


@dataclass(frozen=True)
class ToolCall:
    """The model asks for a tool. A request only: the policy gate decides (ADR-0005)."""

    call_id: str
    name: str
    args: Mapping[str, Any] = field(default_factory=dict[str, Any])


@dataclass(frozen=True)
class ToolCallCancelled:
    """The server withdrew pending calls. Not sent for every abandoned call (ADR-0016)."""

    call_ids: tuple[str, ...]


@dataclass(frozen=True)
class Interrupted:
    """The user spoke over the model; queued speech must be dropped (ADR-0015)."""


@dataclass(frozen=True)
class TurnComplete:
    """The model finished its turn."""


@dataclass(frozen=True)
class GoAway:
    """The connection will close soon; reconnect with the latest handle (ADR-0007)."""

    seconds_left: float


@dataclass(frozen=True)
class ResumptionHandle:
    """A handle to resume this session on a new connection."""

    handle: str
    resumable: bool


@dataclass(frozen=True)
class Usage:
    """Tokens billed for a turn, as reported by the service (feeds the quota meter, ADR-0017)."""

    prompt_tokens: int
    response_tokens: int

    @property
    def total(self) -> int:
        return self.prompt_tokens + self.response_tokens


@dataclass(frozen=True)
class OverQuota:
    """The service ended the connection because too much was used."""


VoiceEvent = (
    AudioOut
    | SaidText
    | HeardText
    | ToolCall
    | ToolCallCancelled
    | Interrupted
    | TurnComplete
    | GoAway
    | ResumptionHandle
    | Usage
    | OverQuota
)


@dataclass(frozen=True)
class Picture:
    """What the user shows the model."""

    jpeg: bytes
    note: str  # what it is, for the model


class Reply(Enum):
    """How the model is to take a tool result."""

    FINAL = auto()  # speak about it
    SILENT = auto()  # know it, and say nothing
    INTERIM = auto()  # speak about it; the final one is still to come


class NotConnectedError(RuntimeError):
    """A send outside connect()..close(), or on a connection the server already closed."""


class ResumeRefusedError(RuntimeError):
    """The server answered, and will not give the earlier conversation back."""


class VoiceBackend(Protocol):
    """A live, bidirectional voice session."""

    async def connect(self, resume_handle: str | None = None) -> None:
        """Open the session, resuming an earlier one when a handle is given. ResumeRefusedError if
        the server does not want to resume it."""
        ...

    async def send_audio(self, pcm: bytes) -> None:
        """Send microphone audio (16 kHz mono PCM), at real-time pace. The first chunk after a
        connect or an `end_turn` starts the user's turn, and cuts off any answer (ADR-0022)."""
        ...

    async def end_turn(self) -> None:
        """The client decided the user stopped speaking (ADR-0013, ADR-0022)."""
        ...

    async def send_turn(self, pcm: bytes, note: str) -> None:
        """A whole spoken turn at once, instead of `send_audio` and `end_turn`. It always cuts off
        the answer under way, where live audio does so only if words are made out (ADR-0023).
        `note` tells the model what it is to make of it."""
        ...

    async def send_picture(self, picture: Picture, *, answer: bool = False) -> None:
        """Belongs to the user's turn: call it just before one, or in the middle of a spoken one.
        By itself it gets no answer, unless `answer`: then it is a turn. Not as a tool result: the
        model sees those too blurred to read (ADR-0029)."""
        ...

    async def send_text(self, text: str, *, answer: bool = True) -> None:
        """A complete user turn as text (used by the task suite, ADR-0009). Without `answer`,
        something for the model to know before the next one."""
        ...

    async def send_tool_result(
        self, call_id: str, name: str, result: Mapping[str, Any], how: Reply = Reply.FINAL
    ) -> None:
        """Answer a tool call. `silent` tells the model the call ended without it speaking."""
        ...

    def set_compression_trigger(self, trigger_tokens: int) -> None:
        """Compress context once history reaches this many tokens, from the next connect on
        (ADR-0017 lowers it when the free-tier quota runs hot)."""
        ...

    def events(self) -> AsyncIterator[VoiceEvent]:
        """Server events, in order, until the connection closes."""
        ...

    async def close(self) -> None:
        """Close the connection. Safe to call twice."""
        ...
