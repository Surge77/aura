"""The link's states, settings and the events it adds to the voice stream."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from jarvis.voice.base import VoiceEvent


class LinkState(StrEnum):
    STOPPED = "stopped"
    CONNECTING = "connecting"  # input is buffered
    READY = "ready"
    OFFLINE = "offline"  # gave up; `ensure_ready()` tries again


@dataclass(frozen=True)
class Connected:
    generation: int  # bumped on every connection; tool results are bound to one
    resumed: bool
    reason: str


@dataclass(frozen=True)
class Disconnected:
    reason: str  # dropped | go_away | idle | request | offline
    mid_turn: bool  # the user or the model was mid-turn: the trace marks it


LinkEvent = VoiceEvent | Connected | Disconnected


@dataclass(frozen=True)
class ConnectAttempt:
    reason: str
    resumed: bool
    ms: float
    ok: bool


@dataclass(frozen=True)
class LinkSettings:
    idle_recycle_s: float = 100.0  # the server drops a socket idle for 120 s, without warning
    max_buffered_audio_s: float = 15.0
    backoff_s: tuple[float, ...] = (0.5, 1.0, 2.0, 4.0, 8.0)
    go_away_margin_s: float = 1.0  # reconnect this long before a goAway deadline at the latest
    answer_wait_s: float = 10.0  # how long a finished user turn keeps the connection busy
    poll_s: float = 0.05


class Stop:
    """End of the link's event stream (the link was closed)."""
