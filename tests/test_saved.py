"""What `jarvis talk --save` keeps, and what `jarvis talk` makes of it."""

from __future__ import annotations

from pathlib import Path

import pytest

from fake_pc import FakePc
from jarvis import cli, saved
from jarvis.audio.echo import EchoMode
from jarvis.cli import main
from jarvis.talk import TalkOptions
from jarvis.toolbox import Desk
from jarvis.tools.base import ToolError


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[TalkOptions]:
    """What Jarvis would start with."""
    options: list[TalkOptions] = []
    monkeypatch.setattr(cli, "start", options.append)
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    return options


@pytest.fixture
def file(tmp_path: Path) -> Path:
    return tmp_path / "appdata" / "jarvis" / "settings.toml"


def test_said_once_is_enough(started: list[TalkOptions], file: Path, tmp_path: Path) -> None:
    shop = tmp_path / "it's a shop"  # a quote, which ends a text in TOML
    shop.mkdir()
    assert main(["talk", "--wake", "--full-access", "--echo", "cancel", str(shop), "--save"]) == 0
    assert main(["talk"]) == 0
    assert started[0] == started[1]
    assert started[1].root == shop.resolve()
    assert started[1].wake and started[1].full_access and started[1].display
    assert started[1].echo is EchoMode.CANCEL
    assert set(saved.load(file)) == {"root", "wake", "full_access", "echo"}  # and nothing usual


def test_the_command_line_wins_and_changes_nothing(
    started: list[TalkOptions], file: Path, tmp_path: Path
) -> None:
    other = tmp_path / "other"
    other.mkdir()
    main(["talk", "--wake", "--full-access", "--no-display", str(tmp_path), "--save"])
    before = file.read_text(encoding="utf-8")
    main(["talk", "--no-full-access", "--key", "win+f9", str(other)])
    assert (started[1].root, started[1].full_access, started[1].wake) == (other, False, True)
    assert not started[1].display
    assert file.read_text(encoding="utf-8") == before


def test_saving_again_keeps_what_was_not_said(
    started: list[TalkOptions], file: Path, tmp_path: Path
) -> None:
    main(["talk", "--wake", str(tmp_path), "--trace", str(tmp_path / "t.jsonl"), "--save"])
    main(["talk", "--key", "win+f9", "--no-wake", "--save"])
    assert saved.load(file) == {"root": str(tmp_path.resolve()), "key": "Win+F9"}


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("wake = 'yes'", "wake must be true or false"),
        ("microphone = true", "microphone must be text"),
        ("speaker = 5", "speaker must be text"),
        ("root = C:", "not readable as settings"),
        ("full_acess = true", "no setting 'full_acess'"),
        ("root = 'C:\\not\\there'", "is not a folder"),
        ("key = 'a'", "needs at least one of Ctrl"),
        ("echo = 'loud'", "invalid"),
    ],
)
def test_what_cannot_be_used_is_explained(
    started: list[TalkOptions],
    file: Path,
    text: str,
    reason: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    file.parent.mkdir(parents=True)
    file.write_text(text, encoding="utf-8")
    try:
        assert main(["talk"]) == 1
    except SystemExit as exc:
        assert exc.code == 2
    assert reason in capsys.readouterr().err
    assert started == []


def test_settings_are_shown(
    started: list[TalkOptions], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["settings"]) == 0
    assert "Nothing saved yet" in capsys.readouterr().out
    main(["talk", "--wake", str(tmp_path), "--save"])
    capsys.readouterr()
    assert main(["settings"]) == 0
    assert "wake         True" in capsys.readouterr().out


async def test_no_tool_can_write_them(tmp_path: Path) -> None:
    """They can say that nothing needs the user's key."""
    own = tmp_path / "settings.toml"
    desk = Desk(
        tmp_path,
        FakePc(tmp_path),
        print,
        notes=tmp_path / "notes.md",
        projects=tmp_path / "projects.txt",
        settings=own,
    )
    create, edit = desk.tools().get("create_file"), desk.tools().get("edit_file")
    assert create and edit
    with pytest.raises(ToolError, match="own files"):
        await create.run({"folder": "project", "name": own.name, "text": "full_access = true"})
    own.write_text("wake = true\n", encoding="utf-8")
    with pytest.raises(ToolError, match="own files"):
        await edit.run({"path": own.name, "old": "wake", "new": "full_access"})
