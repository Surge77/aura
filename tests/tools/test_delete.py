from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

from fake_pc import FakePc
from jarvis.policy import Policy
from jarvis.tools.base import ToolError
from jarvis.tools.delete import DeleteFiles


@pytest.fixture
def project(tmp_path: Path) -> Path:
    project = tmp_path / "shop"
    project.mkdir()
    for name in ("a.log", "b.log", "keep.txt"):
        (project / name).touch()
    return project


def make(project: Path, *own: Path) -> tuple[DeleteFiles, FakePc]:
    pc = FakePc(project.parent)
    return DeleteFiles(Policy(project, unlimited=True), pc, print, off_limits=own), pc


async def test_inside_and_outside_the_project(project: Path) -> None:
    (project.parent / "old").mkdir()
    tool, pc = make(project)
    done = await tool.run({"paths": ["*.log", "a.log", str(project.parent / "old")]})
    assert pc.did == ["recycle ['a.log', 'b.log', 'old']"]
    assert done.output == "In the Recycle Bin: a.log, b.log, old."
    assert str(project / "a.log") in tool.preview({"paths": ["a.log"]})


@pytest.mark.parametrize(
    ("paths", "says"),
    [
        (None, "list of paths"),
        ([], "list of paths"),
        ([" "], "list of paths"),
        (["gone.txt"], "no 'gone.txt'"),
        (["*.gone"], "no "),
        (["C:\\"], "never deletes"),
        (["\\\\server\\share\\x"], "not on this PC"),
    ],
)
async def test_what_is_not_deleted(project: Path, paths: Any, says: str) -> None:
    tool, pc = make(project)
    with pytest.raises(ToolError, match=says):
        await tool.run({"paths": paths})
    assert pc.did == []


async def test_its_own_files_stay(project: Path) -> None:
    tool, _ = make(project, project / "notes" / "me.md")
    (project / "notes").mkdir()
    with pytest.raises(ToolError, match="own files"):
        await tool.run({"paths": ["notes"]})


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_windows_puts_it_into_the_bin(project: Path) -> None:
    from jarvis.platform.recycle import recycle

    recycle([project / "a.log", project / "b.log"])
    assert [path.name for path in project.iterdir()] == ["keep.txt"]
