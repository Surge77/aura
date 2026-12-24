"""The project folders Jarvis may switch between: a list only the user can add to (ADR-0028).

One folder per line, in a text file they can edit. `jarvis projects add` writes it; no tool does,
because being on it lets Jarvis read everything in the folder that is not sensitive.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path

from jarvis.names import Found, find_only


class ProjectsError(Exception):
    """The list cannot be read or changed. The message is fit to show the user."""


def default_path(environ: Mapping[str, str] = os.environ) -> Path:
    base = environ.get("APPDATA")
    return (Path(base) if base else Path.home() / ".config") / "jarvis" / "projects.txt"


def listed(path: Path) -> list[Path]:
    """The folders on the list, whether they exist or not."""
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        return []
    except (OSError, UnicodeDecodeError) as exc:
        raise ProjectsError(f"Cannot read {path}.") from exc
    return [Path(line.strip()) for line in lines if line.strip()]


def add(path: Path, folder: Path) -> None:
    folders = listed(path)
    if folder not in folders:
        _write(path, [*folders, folder])


def remove(path: Path, folder: Path) -> None:
    folders = listed(path)
    if folder not in folders:
        raise ProjectsError(f"{folder} is not on the list.")
    _write(path, [f for f in folders if f != folder])


class Projects:
    """The open project and the ones Jarvis may switch to."""

    def __init__(self, path: Path, started_in: Path, on_switch: Callable[[Path], None]) -> None:
        self._path = path
        self._started_in = started_in
        self._on_switch = on_switch
        self.current = started_in

    def allowed(self) -> dict[str, Path]:
        """By name, read again every time: the user may add one while Jarvis runs."""
        folders = dict.fromkeys([self._started_in, *listed(self._path)])
        there = [f for f in folders if f.is_absolute() and f.is_dir()]
        names = [f.name.casefold() for f in there]
        return {  # two called "api" are told apart by the folder they are in
            f.name if names.count(f.name.casefold()) == 1 and f.name else str(f): f for f in there
        }

    def find(self, name: str) -> Found[Path]:
        allowed = self.allowed()
        if name in allowed:  # word for word: "one-api" and "oneapi" sound the same
            return Found(allowed[name])
        return find_only(name, allowed.items())

    def switch(self, folder: Path) -> None:
        self.current = folder
        self._on_switch(folder)

    def described(self) -> str:
        try:
            others = [name for name, folder in self.allowed().items() if folder != self.current]
        except ProjectsError:
            others = []
        also = f" You can switch to: {', '.join(others)}." if others else ""
        return f"Open project: {self.current.name or self.current}.{also}"


def _write(path: Path, folders: list[Path]) -> None:
    """All or nothing, like the notes."""
    temporary: str | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False
        ) as file:
            temporary = file.name
            file.write("".join(f"{folder}\n" for folder in folders))
        Path(temporary).replace(path)
    except OSError as exc:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)
        raise ProjectsError(f"Cannot write {path}: {exc.strerror}.") from exc
