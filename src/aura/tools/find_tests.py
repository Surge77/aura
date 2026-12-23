"""Is there a test with that name? Asked before the user is, so a guess costs them no key press.

A look at the text of the test files, not at what pytest would collect: that would run them. When
the text cannot tell, the answer is yes.
"""

from __future__ import annotations

import os
import re
from collections.abc import Sequence
from pathlib import Path

MAX_FILES = 300  # more than that takes too long to look through
MAX_FOLDERS = 500
_TEST_FILE = re.compile(r"test_.*\.py|.*_test\.py")
_NAMED = re.compile(r"^\s*(?:async\s+)?(?:def|class)\s+(\w+)", re.MULTILINE)
# These give tests names that are not in the text, or not as the name of a function.
_MADE_UP = re.compile(r"parametrize|params\s*=|pytest_generate_tests|pytest_collect")
_OTHER_FILES = re.compile(r"^\s*python_files\s*=", re.MULTILINE)
_SETTINGS = ("pytest.ini", "pyproject.toml", "tox.ini", "setup.cfg")
_NOT_THEIRS = {"build", "dist", "node_modules", "venv", "site-packages", "__pycache__"}


def may_exist(words: Sequence[str], root: Path, target: Path | None) -> bool:
    """False only if it is clear that no test has all these words in its name or path."""
    if any(_OTHER_FILES.search(_text(root / name)) for name in _SETTINGS):
        return True
    files = _files(root, target)
    if not files:
        return True
    folders = {folder for file in files for folder in file.parents if folder.is_relative_to(root)}
    if any(_MADE_UP.search(_text(folder / "conftest.py")) for folder in folders):
        return True
    wanted = [word.lower() for word in words]
    for file in files:
        text = _text(file)
        if not text or _MADE_UP.search(text):
            return True
        # Joined, because a test may be found by its class and its own name together.
        everything = " ".join([file.relative_to(root).as_posix(), *_NAMED.findall(text)]).lower()
        if all(word in everything for word in wanted):
            return True
    return False


def _text(file: Path) -> str:
    try:
        return file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _files(root: Path, target: Path | None) -> list[Path]:
    """The test files; none if there are too many to look through."""
    if target is not None and target.is_file():
        return [target]
    found: list[Path] = []
    for number, (folder, folders, names) in enumerate(os.walk(target or root)):
        folders[:] = [name for name in folders if name not in _NOT_THEIRS and name[0] != "."]
        found += [Path(folder, name) for name in names if _TEST_FILE.fullmatch(name)]
        if number >= MAX_FOLDERS or len(found) > MAX_FILES:
            return []
    return found
