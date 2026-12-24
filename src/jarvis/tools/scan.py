"""Looks through many files for a text. `tools/search.py` says what comes of it.

Nothing here may depend on what a secret says, not even a number: whoever plants text could ask
Jarvis to search for a guess and learn from the answer whether it was right. So secret files are
left out before they are opened, under any name Windows has for them. A line counts only for what it
says after redaction, and `[REDACTED]` itself matches nothing. Only the time still differs by a
little.
"""

from __future__ import annotations

import os
import re
import stat
import threading
import time
from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from jarvis.policy import PathDeniedError, Policy, is_sensitive
from jarvis.redact import REDACTED
from jarvis.tools.find_tests import NOT_THEIRS
from jarvis.tools.fs import clean_lines, load

AT_ONCE = 8  # the first look at a file takes Windows some milliseconds, however short it is
ENOUGH = 300  # files: nobody can do anything with more
KEPT_LINES = 8
LINE_CHARS = 200
KEPT_NAMES = 10
_KEPT_RENAMED = 5
_BEFORE_MATCH = 60
_MAX_NAME = 1000  # characters; the rest of a planted list
# Another way to write a name: a data stream, or an ending that Windows drops.
_ODD = re.compile(r":|[. ](?:/|$)")
_NOTHING = "\n" * len(REDACTED)  # no pattern contains it, and what follows stays in its place


class Limit:
    """When to stop: at a time, or when nobody wants the answer. A thread cannot be cancelled."""

    def __init__(self, seconds: float) -> None:
        self._until = time.monotonic() + seconds
        self._stopped = threading.Event()

    def stop(self) -> None:
        self._stopped.set()

    @property
    def reached(self) -> bool:
        return self._stopped.is_set() or time.monotonic() > self._until


@dataclass(frozen=True)
class Hit:
    name: str
    count: int
    lines: Sequence[tuple[int, str]]  # the first few, with their numbers
    renamed: Sequence[str] = ()  # what it is called where this file passes it on


@dataclass
class Found:
    hits: list[Hit] = field(default_factory=list[Hit])
    names: list[str] = field(default_factory=list[str])  # files that are called that, the first
    more_names: int = 0
    searched: int = 0
    cut: int = 0  # so long that only the start was searched
    left: int = 0  # not searched: no time, or enough found
    folders: list[str] = field(default_factory=list[str])  # other repositories inside this one


@dataclass(frozen=True)
class _Seen:
    hit: Hit | None = None
    cut: bool = False
    text: bool = True
    folder: bool = False


def files_in(target: Path, root: Path, listed: Sequence[str] | None, limit: Limit) -> list[str]:
    """All that may be searched, relative to the project. `listed`: what git says is there."""
    start = _below(root, target)
    names = _walk(target, root, limit) if listed is None else (start + name for name in listed)
    return [
        name
        for name in names
        if len(name) <= _MAX_NAME
        and not _ODD.search(name)
        and not is_sensitive(PurePosixPath(name))
    ]


def _below(root: Path, folder: str | Path) -> str:
    """What the names in a folder start with. Text, because paths take long to make."""
    relative = os.path.relpath(folder, root).replace("\\", "/")
    return "" if relative == "." else f"{relative}/"


def _walk(target: Path, root: Path, limit: Limit) -> Iterator[str]:
    """Without git: everything but what programs usually make."""
    if target.is_file():
        yield target.relative_to(root).as_posix()
    for folder, folders, names in os.walk(target):
        if limit.reached:
            return
        folders[:] = sorted(
            name
            for name in folders
            if name not in NOT_THEIRS
            and (name[0] != "." or name == ".github")
            and not _is_link(os.path.join(folder, name))  # noqa: PTH118 - as fast as it gets
        )
        start = _below(root, folder)
        yield from (start + name for name in sorted(names))


class _Places:
    """Which names mean the file at that very place. Behind a link or a junction is another one,
    perhaps on another computer, where Windows would log in to look."""

    def __init__(self, policy: Policy, root: Path) -> None:
        self._policy = policy
        self._root = root
        self._known: dict[str, bool] = {"": True}

    def has(self, name: str) -> bool:
        if "~" in name and not self.real(name):  # ENV~1 is a short name for .env
            return False
        folder = name.rpartition("/")[0]
        if folder not in self._known:
            at, fine = "", True
            for part in folder.split("/"):
                at = f"{at}/{part}" if at else part
                fine = fine and not _is_link(f"{self._root}/{at}")
                self._known[at] = fine
        return self._known[folder]

    def real(self, name: str) -> bool:
        try:
            path = self._policy.resolve(name)
        except PathDeniedError:
            return False
        return path.is_file() and _below(self._root, path)[:-1].lower() == name.lower()


def _is_link(path: str) -> bool:
    return os.path.islink(path) or os.path.isjunction(path)  # noqa: PTH114


def look(policy: Policy, files: Sequence[str], pattern: re.Pattern[str], limit: Limit) -> Found:
    root = policy.project_root.resolve()
    found, places = Found(), _Places(policy, root)
    missing: set[str] = set()

    def one(name: str) -> _Seen | str | None:
        return "left" if limit.reached else _in_file(places, root, name, pattern)

    with ThreadPoolExecutor(AT_ONCE, thread_name_prefix="search") as pool:
        for name, seen in zip(files, pool.map(one, files), strict=True):
            if isinstance(seen, str):
                found.left += 1
            elif seen is None:
                missing.add(name)
            elif seen.folder:
                found.folders.append(name)
            elif seen.text:
                found.searched += 1
                found.cut += seen.cut
                if seen.hit is not None:
                    found.hits.append(seen.hit)
                    if len(found.hits) == ENOUGH:
                        limit.stop()
    called = [name for name in files if pattern.search(name) and name not in missing]
    found.names = [name for name in called[:KEPT_NAMES] if places.has(name) and places.real(name)]
    found.more_names = len(called[KEPT_NAMES:])
    return found


def _in_file(places: _Places, root: Path, name: str, pattern: re.Pattern[str]) -> _Seen | None:
    """None if it is not there."""
    path = root / name
    try:
        if not places.has(name):
            return None
        kind = os.lstat(path).st_mode
        if stat.S_ISDIR(kind):
            return _Seen(folder=True)
        if not stat.S_ISREG(kind):  # a link, or a device, which never ends
            return None
        loaded = load(path)
    except (OSError, ValueError):
        return None
    if loaded is None:
        return _Seen(text=False)
    text, cut = loaded
    # Most files end here: what follows takes ten times as long. Nothing is lost, because a match
    # that touches no redacted part is in the text as it was, too.
    if not pattern.search(text) or not places.real(name):
        return _Seen(cut=cut)
    count, first, renamed = 0, list[tuple[int, str]](), list[str]()
    renaming = _renaming(pattern)
    for number, line in enumerate(clean_lines(text, cut=cut), 1):
        open_part = line.replace(REDACTED, _NOTHING)
        if match := pattern.search(open_part):
            count += 1
            if len(first) < KEPT_LINES:
                first.append((number, _around(line, match.start())))
            # On an endless line this would take forever.
            if len(line) <= LINE_CHARS and len(renamed) < _KEPT_RENAMED:
                renamed += renaming.findall(open_part)
    return _Seen(Hit(name, count, first, renamed) if count else None, cut=cut)


def _renaming(pattern: re.Pattern[str]) -> re.Pattern[str]:
    """`import x as y`, `export { x as y }` and a line of a longer list. Not `except X as y`."""
    return re.compile(
        rf"(?:^\s*|[{{,]\s*|\b(?:import|use)\s+)[\w.:]*(?:{pattern.pattern})\w*\s+as\s+(\w+)",
        pattern.flags,
    )


def _around(line: str, at: int) -> str:
    if len(line) <= LINE_CHARS:
        return line.strip()
    start = max(0, at - _BEFORE_MATCH)
    end = start + LINE_CHARS
    return f"{'...' if start else ''}{line[start:end].strip()}{'...' if end < len(line) else ''}"
