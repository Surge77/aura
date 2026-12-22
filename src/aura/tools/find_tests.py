"""Is there a test with that name? Asked before the user is, so a guess costs them no key press.

A look at the text of the test files, not at what pytest would collect: that would run them.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from itertools import islice
from pathlib import Path

MAX_FILES = 300  # more than that takes too long to look through
_NAMED = re.compile(r"^\s*(?:async\s+)?(?:def|class)\s+(\w+)", re.MULTILINE)
_USUAL = ("tests", "test")


def may_exist(words: Sequence[str], root: Path, target: Path | None) -> bool:
    """False only if it is clear that no test has all these words in its name or path."""
    files = list(islice(_files(root, target), MAX_FILES + 1))
    if not files or len(files) > MAX_FILES:
        return True
    wanted = [word.lower() for word in words]
    for file in files:
        where = file.relative_to(root).as_posix().lower()
        try:
            names = _NAMED.findall(file.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            return True
        # Joined, because a test may be found by its class and its own name together.
        everything = " ".join([where, *names]).lower()
        if all(word in everything for word in wanted):
            return True
    return False


def _files(root: Path, target: Path | None) -> Iterator[Path]:
    if target is not None and target.is_file():
        yield target
        return
    folders = [target] if target else [root / name for name in _USUAL if (root / name).is_dir()]
    for folder in folders or [root]:
        for pattern in ("test_*.py", "*_test.py"):
            # Without folders of their own, tests lie next to the code: only the top is looked at.
            yield from folder.rglob(pattern) if folder != root else folder.glob(pattern)
