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
class Thing:
    """Something in a window that can be clicked."""

    name: str
    kind: str  # button, link, field ...
    x: int  # its middle, in pixels of the desktop
    y: int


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


class Shortcut(StrEnum):
    """The only key combinations Jarvis presses, and only in a browser."""

    NEW_TAB = "new"
    CLOSE_TAB = "close"
    REOPEN_TAB = "reopen"
    NEXT_TAB = "next"
    PREVIOUS_TAB = "previous"


class Folder(StrEnum):
    DESKTOP = "desktop"
    DOCUMENTS = "documents"
    DOWNLOADS = "downloads"
    PICTURES = "pictures"
    MUSIC = "music"
    VIDEOS = "videos"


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

    def front_window(self) -> Window | None:
        """The window the user is working in, if it is one of `open_windows`."""
        ...

    def title_of(self, window: Window) -> str: ...
    def to_front(self, window: Window) -> None:
        """Returns once it is in front, or raises."""
        ...

    def maximize(self, window: Window) -> None: ...
    def minimize(self, windows: Sequence[Window]) -> None: ...
    def press(self, window: Window, shortcut: Shortcut) -> None:
        """Only if this window is in front: else it would go to another one."""
        ...

    def write(self, window: Window, text: str, *, enter: bool) -> None:
        """Types it where the cursor is. The same condition."""
        ...

    def open_path(self, path: Path) -> None:
        """Like a double-click. The caller has made sure that it is not a program."""
        ...

    def things_in_front(self) -> list[Thing]:
        """What the window in front has, by name."""
        ...

    def on_picture(self, x: float, y: float) -> tuple[int, int]:
        """The pixel at this place of the last picture, in thousandths of its size."""
        ...

    def click(self, x: int, y: int, *, button: str = "left", times: int = 1) -> None: ...
    def scroll(self, notches: int, x: int, y: int) -> None: ...
    def press_keys(self, keys: str, times: int = 1) -> None:
        """Such as "ctrl+s". ValueError if there are no such keys."""
        ...

    def recycle(self, paths: Sequence[Path]) -> None:
        """Into the Recycle Bin, all of them."""
        ...

    def lock(self) -> None: ...
    def shut_down(self, *, restart: bool) -> None:
        """A program with unsaved work asks the user first, and may stop it."""
        ...

    def sleep(self) -> None:
        """Returns when the PC wakes up."""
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
