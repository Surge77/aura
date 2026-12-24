from __future__ import annotations

from pathlib import Path

import pytest

from fake_pc import FakePc
from jarvis.cli import main
from jarvis.notes import About
from jarvis.projects import Projects, ProjectsError, add, listed, remove
from jarvis.toolbox import Desk
from jarvis.tools.base import ToolError
from jarvis.tools.project import SwitchProject


@pytest.fixture
def desk(tmp_path: Path) -> Desk:
    for name in ("shop", "blog", "private"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "README.md").write_text(f"the {name}")
    file = tmp_path / "jarvis" / "projects.txt"
    add(file, tmp_path / "blog")
    return Desk(
        tmp_path / "shop", FakePc(tmp_path), print, notes=tmp_path / "notes.md", projects=file
    )


async def test_switching_takes_the_file_tools_and_the_notes_along(desk: Desk) -> None:
    desk.notes.add("Deploys on Fridays.", About.PROJECT)
    tools = desk.tools()
    switch, read = tools.get("switch_project"), tools.get("read_file")
    assert switch is not None
    assert read is not None

    result = await switch.run({"name": "Blog"})
    assert "blog is open now" in result.output
    assert "Fridays" not in result.output
    assert "the blog" in (await read.run({"path": "README.md"})).output
    assert (await read.run({"path": "../shop/README.md"})).error

    back = await switch.run({"name": "shop"})
    assert "Deploys on Fridays." in back.output
    assert "the shop" in (await read.run({"path": "README.md"})).output


async def test_only_what_the_user_allowed(desk: Desk, tmp_path: Path) -> None:
    switch = SwitchProject(desk.projects, desk.notes, print)
    for name in ("private", str(tmp_path / "private"), "../private", ""):
        with pytest.raises(ToolError):
            await switch.run({"name": name})
    assert desk.projects.current == tmp_path / "shop"

    add(tmp_path / "jarvis" / "projects.txt", tmp_path / "private")  # while Jarvis runs
    await switch.run({"name": "private"})
    assert desk.policy.project_root == tmp_path / "private"


def test_folders_with_the_same_name_and_missing_ones(tmp_path: Path) -> None:
    for name in ("one/api", "two/api", "web"):
        (tmp_path / name).mkdir(parents=True)
    file = tmp_path / "projects.txt"
    for name in ("two/api", "web", "gone"):
        add(file, tmp_path / name)
    add(file, Path("relative"))
    projects = Projects(file, tmp_path / "one" / "api", lambda _: None)
    one, two = tmp_path / "one" / "api", tmp_path / "two" / "api"

    assert projects.allowed() == {str(one): one, str(two): two, "web": tmp_path / "web"}
    assert projects.find("api").item is None
    assert projects.described() == f"Open project: api. You can switch to: {two}, web."


def test_the_list_is_the_users(tmp_path: Path) -> None:
    file = tmp_path / "projects.txt"
    assert listed(file) == []
    add(file, tmp_path)
    add(file, tmp_path)
    assert listed(file) == [tmp_path]
    remove(file, tmp_path)
    assert listed(file) == []
    with pytest.raises(ProjectsError, match="not on the list"):
        remove(file, tmp_path)
    file.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(ProjectsError, match="Cannot read"):
        listed(file)


def test_the_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    (tmp_path / "shop").mkdir()

    assert main(["projects"]) == 0
    assert "Empty" in capsys.readouterr().out
    assert main(["projects", "add", str(tmp_path / "shop")]) == 0
    assert str(tmp_path / "shop") in capsys.readouterr().out
    assert main(["projects", "add", str(tmp_path / "nope")]) == 1
    assert "is not a folder" in capsys.readouterr().err
    (tmp_path / "shop").rmdir()
    main(["projects"])
    assert "(not there)" in capsys.readouterr().out
    assert main(["projects", "remove", str(tmp_path / "shop")]) == 0


def test_paths_that_sound_the_same(tmp_path: Path) -> None:
    one, two = tmp_path / "one-api" / "api", tmp_path / "oneapi" / "api"
    for folder in (one, two):
        folder.mkdir(parents=True)
    add(tmp_path / "p.txt", two)
    projects = Projects(tmp_path / "p.txt", one, lambda _: None)
    assert projects.find(str(two)).item == two
    assert projects.find(str(two).replace("\\", " ")).item is None


def test_a_failed_write_keeps_the_list(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    file = tmp_path / "p.txt"
    add(file, tmp_path)

    def fail(*_: object) -> None:
        raise OSError(28, "No space left")

    monkeypatch.setattr(Path, "replace", fail)
    with pytest.raises(ProjectsError, match="No space"):
        add(file, tmp_path / "other")
    assert listed(file) == [tmp_path]
    assert [p.name for p in tmp_path.iterdir()] == ["p.txt"]
