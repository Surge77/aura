"""Looks through many files for a text. `tools/search.py` says what comes of it.

Nothing here may depend on what a secret says, not even a number: whoever plants text could ask
AURA to search for a guess and learn from the answer whether it was right. So secret files are left
out before they are opened, a file is redacted before its lines are matched, and a file that
`Policy.resolve` refuses counts as one without the text.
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

from aura.policy import PathDeniedError, Policy, is_sensitive
from aura.tools.find_tests import NOT_THEIRS
from aura.tools.fs import clean_lines, load

AT_ONCE = 8  # the first look at a file takes Windows some milliseconds, however short it is
ENOUGH = 300  # files: nobody can do anything with more
KEPT_LINES = 8
LINE_CHARS = 200
_BEFORE_MATCH = 60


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
    names: list[str] = field(default_factory=list[str])  # files that are called that
    searched: int = 0
    cut: int = 0  # so long that only the start was searched
    left: int = 0  # not searched: no time, or enough found
    folders: list[str] = field(default_factory=list[str])  # other repositories inside this one


@dataclass(frozen=True)
class _Seen:
    hit: Hit | None = None
    cut: bool = False
    folder: bool = False


def files_in(target: Path, root: Path, listed: Sequence[str] | None, limit: Limit) -> list[str]:
    """All that may be searched, relative to the project. `listed`: what git says is there."""
    start = _below(root, target)
    names = (start + name for name in listed) if listed else _walk(target, root, limit)
    return [name for name in names if not is_sensitive(PurePosixPath(name))]


def _below(root: Path, folder: str | Path) -> str:
    """What the names in a folder start with. Text, because paths take long to make."""
    relative = os.path.relpath(folder, root).replace("\\", "/")
    return "" if relative == "." else f"{relative}/"


def _walk(target: Path, root: Path, limit: Limit) -> Iterator[str]:
    """Without git: everything but what programs usually make."""
    if target.is_file():
        yield target.relative_to(root).as_posix()
    for folder, folders, names in os.walk(target):  # does not follow links
        if limit.reached:
            return
        folders[:] = sorted(
            name
            for name in folders
            if name not in NOT_THEIRS and (name[0] != "." or name == ".github")
        )
        start = _below(root, folder)
        yield from (start + name for name in sorted(names))


def look(policy: Policy, files: Sequence[str], pattern: re.Pattern[str], limit: Limit) -> Found:
    root, found = policy.project_root.resolve(), Found()

    def one(name: str) -> _Seen | str | None:
        return "left" if limit.reached else _in_file(policy, root, name, pattern)

    with ThreadPoolExecutor(AT_ONCE, thread_name_prefix="search") as pool:
        for name, seen in zip(files, pool.map(one, files), strict=True):
            if isinstance(seen, str):
                found.left += 1
            elif seen is not None and seen.folder:
                found.folders.append(name)
            elif seen is not None:
                found.searched += 1
                found.cut += seen.cut
                if seen.hit is not None:
                    found.hits.append(seen.hit)
                    if len(found.hits) == ENOUGH:
                        limit.stop()
    found.names = [name for name in files if pattern.search(name) and _allowed(policy, name)]
    return found


def _allowed(policy: Policy, name: str) -> bool:
    try:
        return policy.resolve(name).is_file()
    except PathDeniedError:
        return False


def _in_file(policy: Policy, root: Path, name: str, pattern: re.Pattern[str]) -> _Seen | None:
    """None if it is not there or no text."""
    path = root / name
    try:
        kind = os.lstat(path).st_mode
        if stat.S_ISDIR(kind):
            return _Seen(folder=True)
        # Not a link, which could lead to another computer, nor a device, which never ends.
        loaded = load(path) if stat.S_ISREG(kind) else None
    except (OSError, ValueError):
        return None
    if loaded is None:
        return None
    text, cut = loaded
    # Most files end here: what follows takes ten times as long.
    if not pattern.search(text) or not _allowed(policy, name):
        return _Seen(cut=cut)
    count, first, renamed = 0, list[tuple[int, str]](), list[str]()
    renaming = _renaming(pattern)
    for number, line in enumerate(clean_lines(text, cut=cut), 1):
        if match := pattern.search(line):
            count += 1
            if len(first) < KEPT_LINES:
                first.append((number, _around(line, match.start())))
            if len(line) <= LINE_CHARS:  # on an endless one this would take forever
                renamed += renaming.findall(line)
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
