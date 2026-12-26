"""What the session shows and plays through: the seams the audio layer and the HUD implement."""

from __future__ import annotations

from enum import Enum, StrEnum, auto
from typing import Protocol


class State(StrEnum):
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"


class Onset(Enum):
    """What the session made of the user starting to talk (ADR-0022)."""

    REFUSED = auto()  # the quota said no: send none of it
    TURN = auto()  # the user's turn: send it all
    UNSURE = auto()  # hold it until it is known whose voice it is, then ask again
    OVER_JARVIS = auto()  # Jarvis is talking: hold it until it is known to be the user


class Speaker(Protocol):
    """Playback of the model's 24 kHz speech."""

    @property
    def playing(self) -> bool: ...

    @property
    def unplayed(self) -> int:
        """Bytes of speech still waiting to be played."""
        ...

    def play(self, pcm: bytes) -> None: ...

    def flush(self) -> None: ...

    def duck(self) -> None: ...

    def unduck(self) -> None: ...


class Observer(Protocol):
    """What a HUD or console shows."""

    def on_state(self, state: State) -> None: ...

    def on_caption(self, who: str, text: str) -> None: ...  # who: "user" | "jarvis"

    def on_notice(self, text: str) -> None: ...


class QuietObserver:
    def on_state(self, state: State) -> None:
        pass

    def on_caption(self, who: str, text: str) -> None:
        pass

    def on_notice(self, text: str) -> None:
        pass
