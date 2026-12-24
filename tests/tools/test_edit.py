from __future__ import annotations

import time
from pathlib import Path

import pytest

from jarvis.policy import Policy
from jarvis.tools.base import ToolError
from jarvis.tools.edit import EditFile

CODE = "def is_late(days):\n    return days > 14\n\n\ndef other():\n    return 14\n"


@pytest.fixture
def file(tmp_path: Path) -> Path:
    path = tmp_path / "orders.py"
    path.write_bytes(CODE.encode())
    return path


@pytest.fixture
def tool(tmp_path: Path) -> EditFile:
    return EditFile(Policy(tmp_path), print, off_limits=[tmp_path / "notes.md"])


async def test_what_is_shown_is_what_is_changed(tool: EditFile, file: Path) -> None:
    args = {"path": "orders.py", "old": "days > 14", "new": "days > 10"}
    shown = tool.preview(args)
    assert "-    return days > 14\n+    return days > 10\n" in shown
    assert shown.endswith(f"in {file.resolve()}")
    assert file.read_text() == CODE

    assert (await tool.run(args)).output.startswith("Changed orders.py. No tests have run")
    assert file.read_text() == CODE.replace("> 14", "> 10")
    assert [p.name for p in file.parent.iterdir()] == ["orders.py"]


def test_the_difference_in_a_long_file_is_quick_and_has_its_line_numbers(
    tool: EditFile, file: Path
) -> None:
    file.write_text("}\n" * 100_000 + "here\n" + "}\n" * 100_000, encoding="utf-8", newline="\n")
    started = time.perf_counter()
    shown = tool.preview({"path": "orders.py", "old": "here", "new": "there\nand there"})
    assert time.perf_counter() - started < 1
    assert "@@ -99999,5 +99999,6 @@\n }\n }\n-here\n+there\n+and there\n }\n }\n" in shown


async def test_line_ends_stay_as_they_are(tool: EditFile, file: Path) -> None:
    file.write_bytes(CODE.replace("\n", "\r\n").encode())
    await tool.run({"path": "orders.py", "old": "14\n\n\ndef other", "new": "10\n\n\ndef other"})
    assert file.read_bytes() == CODE.replace("> 14", "> 10").replace("\n", "\r\n").encode()


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"old": "nothing like it"}, "does not contain"),
        ({"old": ""}, "does not contain"),
        ({"old": "14"}, "2 times"),
        ({"old": "> 14", "new": "> 14"}, "change nothing"),
        ({"old": "> 14", "new": "x\n" * 80}, "Too long"),
        ({"old": "> 14", "new": "[REDACTED]"}, "redacted"),
        ({"path": "missing.py"}, "not a file"),
        ({"path": "../outside.py"}, "outside the project"),
        ({"path": ".env"}, "may hold secrets"),
        ({"path": ".git/hooks/pre-commit"}, "inside .git"),
        ({"path": "notes.md"}, "own files"),
        ({"old": 14}, "must be text"),
    ],
)
async def test_refuses(tool: EditFile, file: Path, change: dict[str, object], reason: str) -> None:
    args = {"path": "orders.py", "old": "> 14", "new": "> 10"} | change
    for act in (tool.preview, tool.run):
        with pytest.raises(ToolError, match=reason):
            if (running := act(args)) and not isinstance(running, str):
                await running
    assert file.read_text() == CODE


async def test_leaves_other_kinds_of_files_alone(tool: EditFile, file: Path) -> None:
    file.write_bytes(b"caf\xe9 > 14")
    with pytest.raises(ToolError, match="UTF-8"):
        tool.preview({"path": "orders.py", "old": "> 14", "new": "> 10"})
