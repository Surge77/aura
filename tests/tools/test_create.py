from __future__ import annotations

from pathlib import Path

import pytest

from fake_pc import FakePc
from jarvis.policy import Policy
from jarvis.tools.base import ToolError
from jarvis.tools.create import MAX_LINES, CreateFile


@pytest.fixture
def tool(tmp_path: Path) -> CreateFile:
    for name in ("shop", "desktop", "documents"):
        (tmp_path / name).mkdir()
    return CreateFile(Policy(tmp_path / "shop"), FakePc(tmp_path), print)


def _everything_in(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.rglob("*"))


async def test_what_is_shown_is_what_is_written(tool: CreateFile, tmp_path: Path) -> None:
    args = {"folder": "documents", "name": "lists/shopping.txt", "text": "milk\r\neggs"}
    path = (tmp_path / "documents" / "lists" / "shopping.txt").resolve()

    assert tool.preview(args) == f"Create a file with this in it:\n> milk\n> eggs\nas {path}"
    assert not path.exists()
    result = await tool.run(args)

    assert path.read_bytes() == b"milk\neggs\n"
    assert result.output == "Created shopping.txt."


async def test_never_over_a_file_that_exists(tool: CreateFile, tmp_path: Path) -> None:
    (tmp_path / "shop" / "a.py").write_text("mine")
    args = {"folder": "project", "name": "a.py", "text": "yours"}
    with pytest.raises(ToolError, match="exists already"):
        tool.preview(args)
    with pytest.raises(ToolError, match="exists already"):
        await tool.run(args)
    assert (tmp_path / "shop" / "a.py").read_text() == "mine"


@pytest.mark.parametrize(
    "name",
    [
        "../outside.txt",
        "C:/Windows/evil.txt",
        ".env",
        "keys/id_rsa",
        ".git/hooks/pre-commit",
        "sub/.GIT/config",
        ".",
        "NUL",
        "a.txt:hidden",
        "a?.txt",
        "a\nb.txt",
        "invoice\u202etxt.exe",
        " ",
    ],
)
async def test_names_that_are_refused(tool: CreateFile, tmp_path: Path, name: str) -> None:
    for folder in ("project", "desktop"):
        with pytest.raises(ToolError):
            await tool.run({"folder": folder, "name": name, "text": "x"})
    assert _everything_in(tmp_path) == ["desktop", "documents", "shop"]


@pytest.mark.parametrize(
    "args",
    [
        {"name": "a.txt", "text": "x"},
        {"folder": "startup", "name": "a.txt", "text": "x"},
        {"folder": "project", "name": "a.txt"},
        {"folder": "project", "name": "a.txt", "text": "x\n" * (MAX_LINES + 1)},
        {"folder": "project", "name": "a.txt", "text": "x" * 5000},
    ],
)
def test_arguments_that_make_no_sense(tool: CreateFile, args: dict[str, object]) -> None:
    with pytest.raises(ToolError):
        tool.preview(args)
