"""The PC as Jarvis's tools see it: what they can ask of Windows, and nothing else.

`jarvis.platform.windows_pc` does it for real; tests and spikes pass stand-ins.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Protocol


class PcError(Exception):
    """Windows did not do it. The message is fit to show the user."""


@dataclass(frozen=True)
class App:
    """An entry of the Start menu."""

    name: str
    app_id: str  # what Windows opens it by; never the model's words


@dataclass(frozen=True)
class Window:
    handle: int
    app: str  # the program's own name for itself, "Google Chrome"
    program: str  # its file name without .exe, "chrome"


@dataclass(frozen=True)
class Screenshot:
    """The monitor the user is working on, and the window in front."""

    jpeg: bytes = field(repr=False)
    width: int
    height: int
    app: str
    title: str


@dataclass(frozen=True)
class Volume:
    percent: int
    muted: bool


@dataclass(frozen=True)
class Battery:
    percent: int
    plugged_in: bool | None  # None: Windows does not know


class MediaKey(StrEnum):
    PLAY_PAUSE = "play_pause"
    NEXT = "next"
    PREVIOUS = "previous"


class Folder(StrEnum):
    DESKTOP = "desktop"
    DOCUMENTS = "documents"


class Pc(Protocol):
    """Every method may block for a moment: call it off the event loop. All raise PcError."""

    def open_url(self, url: str) -> None: ...
    def installed_apps(self) -> list[App]: ...
    def launch(self, app: App) -> None: ...
    def open_windows(self) -> list[Window]: ...

    def ask_to_close(self, windows: Sequence[Window]) -> list[Window]:
        """Like clicking the X: a program with unsaved work asks the user, and may stay open.
        Returns those that cannot be asked, because they run as administrator."""
        ...

    def screenshot(self) -> Screenshot: ...
    def volume(self) -> Volume: ...
    def set_volume(self, percent: int | None = None, muted: bool | None = None) -> None: ...
    def press_media(self, key: MediaKey) -> None: ...
    def battery(self) -> Battery | None:
        """None without a battery, or if Windows does not know."""
        ...

    def folder(self, which: Folder) -> Path: ...

    def ring(self, title: str, text: str) -> None:
        """A chime and a notification. Returns at once."""
        ...
