"""A small project to search, for the tests of search_project."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from jarvis.policy import Policy
from jarvis.tools.base import ToolResult
from jarvis.tools.search import SearchProject

FILES = {
    "src/tax.py": "def with_tax(cents):\n    return cents * 118 // 100\n",
    "src/total.py": "from tax import with_tax\n\n\ndef total(c):\n    return with_tax(c)\n",
    "README.md": "Prices are shown With_Tax.\n",
}


def write(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8", newline="\n")


def git(root: Path, *args: str) -> None:
    program = shutil.which("git") or "git"
    subprocess.run([program, *args], cwd=root, check=True, capture_output=True)  # noqa: S603


async def run(root: Path, text: str, path: str = "", **kw: float) -> ToolResult:
    return await SearchProject(Policy(root), **kw).run({"text": text, "path": path})
