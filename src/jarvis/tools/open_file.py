"""Opening the user's folders, and the documents and media in them.

Like a double-click, which for a program or a script means running it. So only kinds of files that
open in a viewer or an editor are opened, and anything else is not even found.
"""

from __future__ import annotations

import asyncio
import os
import re
import time
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path, PurePosixPath
from typing import Any

from jarvis.names import MAX_CHOICES, find
from jarvis.pc import Folder, Pc, PcError
from jarvis.policy import Policy, is_sensitive
from jarvis.tools.base import Capability, ToolError, ToolResult
from jarvis.tools.find_tests import NOT_THEIRS
from jarvis.tools.repeat import Repeat

PROJECT = "project"
_DOCUMENTS = "txt md log csv pdf rtf doc docx odt xls xlsx ods ppt pptx odp epub zip"
_PICTURES = "png jpg jpeg gif webp bmp heic tif tiff"
_SOUND_AND_VIDEO = "mp3 wav flac m4a aac ogg opus wma mp4 mkv mov avi webm m4v wmv"
OPENED = frozenset(
    f".{kind}" for kinds in (_DOCUMENTS, _PICTURES, _SOUND_AND_VIDEO) for kind in kinds.split()
)
MAX_DEPTH = 3
MAX_SEEN = 20_000
_LOOK_S = 2.0
_SMALL_WORDS = "a the my our of in for from file document folder version called named"
_FILLER = frozenset(_SMALL_WORDS.split())
_NOT_PLAIN = re.compile(r"[^\w .()-]")


class OpenFile:
    name = "open_file"
    description = (
        "Open one of the user's folders, or a document, picture, song or video in it, in its "
        "usual program. It searches the folder for the name itself, so do not list it first. "
        "Without name: the folder itself. Not for programs or code."
    )
    capability = Capability.CONTROL
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "folder": {"type": "string", "enum": [*(str(f) for f in Folder), PROJECT]},
            "name": {"type": "string", "description": "What the user called it, all of it"},
        },
        "required": ["folder"],
    }

    def __init__(self, policy: Policy, pc: Pc, announce: Callable[[str], None]) -> None:
        self._policy = policy
        self._pc = pc
        self._announce = announce
        self._repeat = Repeat()

    def preview(self, args: Mapping[str, Any]) -> str:
        name, folder = args.get("name"), self._root(args.get("folder"))
        return f"Open {str(name)!r} in {folder}" if name else f"Open the folder {folder}"

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        name = args.get("name")
        if name is not None and (not isinstance(name, str) or not name.strip()):
            raise ToolError("'name' must be the name of a file or folder")
        root = self._root(args.get("folder"))
        path, close = (root, ()) if name is None else await asyncio.to_thread(_look, root, name)
        if path is None:
            return _not_found(str(name), str(args.get("folder")), close)
        if self._repeat.is_one(str(path)):
            return ToolResult("It is opening already.", untrusted=False)
        self._repeat.done(str(path))
        try:
            await asyncio.to_thread(self._pc.open_path, path)
        except PcError as exc:
            self._repeat = Repeat()
            raise ToolError(str(exc)) from exc
        self._announce(f"Opened {path}")
        # Anybody can name a file that is downloaded: its name is not to say more than a name.
        return ToolResult(f"{_NOT_PLAIN.sub(' ', path.name)[:80]!r} is opening.", untrusted=False)

    def _root(self, folder: object) -> Path:
        if folder == PROJECT:
            return self._policy.project_root
        try:
            return self._pc.folder(Folder(str(folder)))
        except PcError as exc:
            raise ToolError(str(exc)) from exc
        except ValueError as exc:
            raise ToolError(f"'folder' must be {PROJECT}, {', '.join(Folder)}") from exc


def _not_found(name: str, folder: str, close: tuple[str, ...]) -> ToolResult:
    said = f"Nothing called {name!r} that Jarvis can open is in {folder}."
    if not close:
        return ToolResult(said, untrusted=False, error=True)
    listed = "\n".join(close)
    return ToolResult(
        f"{said} Close to it:\n{listed}\nIf one is clearly meant, call this again with its name.",
        error=True,
    )


def _look(root: Path, name: str) -> tuple[Path | None, tuple[str, ...]]:
    """The file or folder that is called that, the one least deep first."""
    if any(c in name for c in '\\/:*?"<>|'):
        raise ToolError("'name' must be a name, not a path.")
    there = [*_entries(root)]
    named = [(_spoken(n), p) for p in there for n in dict.fromkeys((p.name, p.stem))]
    exact = find(_spoken(name), named, spare_words=0)
    if exact.item is not None:
        return exact.item, ()
    said = _words(name) - _FILLER or _words(name)
    shared = [(len(said & _words(p.name)), p) for p in there]
    holding = [p for count, p in shared if count == len(said)]
    if len(holding) == 1:
        return holding[0], ()
    # Two resumes: which one is for the user to say, or for the model if they have.
    some = [p for count, p in sorted(shared, key=lambda entry: -entry[0]) if count]
    close = [p.name for p in holding or some] or exact.choices
    return None, tuple(dict.fromkeys(close))[:MAX_CHOICES]


def _words(name: str) -> set[str]:
    return set(re.split(r"\W+", _spoken(name).casefold())) - {""}


def _spoken(name: str) -> str:
    return name.replace("_", " ")


def _entries(root: Path) -> Iterator[Path]:
    """What can be opened, level by level. Links are not followed: they can lead anywhere."""
    end, seen = time.monotonic() + _LOOK_S, 0
    level = [root]
    for depth in range(MAX_DEPTH):
        below: list[Path] = []
        for folder in level:
            try:
                entries = sorted(os.scandir(folder), key=lambda entry: entry.name.casefold())
            except OSError:
                continue  # no permission, or gone
            for entry in entries:
                seen += 1
                if seen > MAX_SEEN or time.monotonic() > end:
                    return
                if entry.name.startswith((".", "~$")) or is_sensitive(PurePosixPath(entry.name)):
                    continue
                if entry.is_symlink() or entry.is_junction():
                    continue
                if entry.is_dir():
                    yield Path(entry.path)
                    if depth + 1 < MAX_DEPTH and entry.name.casefold() not in NOT_THEIRS:
                        below.append(Path(entry.path))
                elif Path(entry.name).suffix.casefold() in OPENED:
                    yield Path(entry.path)
        level = below
