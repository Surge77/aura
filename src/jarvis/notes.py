"""What Jarvis remembers between runs: one Markdown file the user can read and edit (ADR-0025).

    ## You
    - Prefers short answers.

    ## Project: C:\\code\\shop
    - Uses pnpm, not npm.

Jarvis is told the lines under "You" and under the project it was opened on, at every connection. It
adds and removes single lines and leaves everything else in the file as the user wrote it. The file
is read again every time, so an edit counts from the next connection.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Mapping
from enum import StrEnum
from pathlib import Path

from jarvis.redact import redact

MAX_NOTE_CHARS = 300
MAX_TOLD_CHARS = 4_000  # about 1k tokens, billed with every turn (ADR-0017)

HEADER = """\
# Jarvis's notes

Jarvis writes here when you ask it to remember something. Edit or delete anything. What stands under
"You", and under the project Jarvis is opened on, is sent to Google with every conversation.
"""


class NotesError(Exception):
    """The notes cannot be read or changed as asked. The message is fit to show the user."""


class About(StrEnum):
    USER = "user"
    PROJECT = "project"


def default_path(environ: Mapping[str, str] = os.environ) -> Path:
    base = environ.get("APPDATA")
    return (Path(base) if base else Path.home() / ".config") / "jarvis" / "notes.md"


class Notes:
    def __init__(self, path: Path, project: Path) -> None:
        self.path = path
        self.left_out = 0  # notes the last `told` had no room for
        self._headings = {About.USER: "You"}
        self.open(project)

    def open(self, project: Path) -> None:
        self._headings[About.PROJECT] = f"Project: {project.resolve()}"

    def told(self) -> dict[About, list[str]]:
        """The lines Jarvis is told, secrets removed. Past the limit the oldest are left out."""
        lines = self._read()
        told = {about: [redact(n).text for n in self._under(lines, about)] for about in About}
        self.left_out = 0
        while _size(told) > MAX_TOLD_CHARS:
            self.left_out += 1
            max(told.values(), key=lambda notes: sum(map(len, notes))).pop(0)
        return told

    def add(self, note: str, about: About) -> str:
        """Save one note; returns it as saved."""
        note = " ".join(note.split()).lstrip("-*# ")
        if not note:
            raise NotesError("There is nothing to remember.")
        if len(note) > MAX_NOTE_CHARS:
            raise NotesError(f"A note can have {MAX_NOTE_CHARS} characters at most. Shorten it.")
        if redact(note).found:
            raise NotesError("That looks like a password or key. Jarvis does not store those.")
        lines = self._read()
        kept = {about: self._under(lines, about) for about in About}
        if note.casefold() in (n.casefold() for n in kept[about]):
            return note  # it knows
        if _size(kept) + len(note) > MAX_TOLD_CHARS:
            raise NotesError(f"The notes are full. Remove some first, in {self.path}.")
        if not lines:
            lines = list[str](HEADER.splitlines())
        span = self._span(lines, about)
        if span is None:
            lines += ["", f"## {self._headings[about]}", f"- {note}"]
        else:
            start, end = span
            while end > start and not lines[end - 1].strip():
                end -= 1  # before the blank lines that set off the next heading
            lines.insert(end, f"- {note}")
        self._write(lines)
        return note

    def remove(self, words: str) -> str:
        """Delete the one note that contains `words`; returns it."""
        wanted = " ".join(words.split()).casefold()
        if not wanted:
            raise NotesError("Say which note to forget.")
        lines = self._read()
        found = [
            n
            for about in About
            for n in range(*(self._span(lines, about) or (0, 0)))
            if lines[n].strip() and wanted in _text(lines[n]).casefold()
        ]
        if not found:
            raise NotesError("There is no note like that.")
        exact = [n for n in found if _text(lines[n]).casefold() == wanted]
        if len(exact or found) > 1:
            listed = "; ".join(_text(lines[n]) for n in found)
            raise NotesError(f"More than one note matches, so none was removed: {listed}")
        removed = _text(lines.pop((exact or found)[0]))
        self._write(lines)
        return removed

    def _under(self, lines: list[str], about: About) -> list[str]:
        start, end = self._span(lines, about) or (0, 0)
        return [_text(line) for line in lines[start:end] if line.strip()]

    def _span(self, lines: list[str], about: About) -> tuple[int, int] | None:
        """Where the lines under a heading start and end."""
        heading = f"## {self._headings[about]}".casefold()
        start = next((n for n, s in enumerate(lines, 1) if s.strip().casefold() == heading), None)
        if start is None:
            return None
        ends = (n for n in range(start, len(lines)) if lines[n].startswith(("# ", "## ")))
        return start, next(ends, len(lines))

    def _read(self) -> list[str]:
        try:
            return self.path.read_text(encoding="utf-8-sig").splitlines()
        except FileNotFoundError:
            return []
        except UnicodeDecodeError as exc:
            raise NotesError(f"{self.path} is not UTF-8 text. Save it as UTF-8.") from exc
        except OSError as exc:
            raise NotesError(f"Cannot read {self.path}: {exc.strerror}.") from exc

    def _write(self, lines: list[str]) -> None:
        """All or nothing: a crash in the middle must not cost the user their notes."""
        temporary: str | None = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                "w", encoding="utf-8", dir=self.path.parent, suffix=".tmp", delete=False
            ) as file:
                temporary = file.name
                file.write("\n".join(lines) + "\n")
            Path(temporary).replace(self.path)
        except OSError as exc:
            if temporary is not None:
                Path(temporary).unlink(missing_ok=True)
            raise NotesError(f"Cannot write {self.path}: {exc.strerror}.") from exc


def _text(line: str) -> str:
    """A note without its bullet."""
    line = line.strip()
    return line[2:].strip() if line.startswith(("- ", "* ")) else line


def _size(notes: Mapping[About, list[str]]) -> int:
    return sum(len(note) for under in notes.values() for note in under)
