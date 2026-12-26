from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from jarvis import commands, talk
from jarvis.audio.echo import EchoMode
from jarvis.audio.model_files import WAKE, ModelFilesError, Models
from jarvis.audit import AuditLog
from jarvis.cli import build_parser, main
from jarvis.talk import SetupError


@pytest.fixture(autouse=True)
def nothing_saved(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("APPDATA", str(tmp_path / "no settings"))


def test_talk_defaults_to_this_folder_and_key() -> None:
    args = build_parser().parse_args(["talk"])

    assert args.root == Path.cwd()
    assert str(args.key) == "Ctrl+Alt+A"
    assert args.look_key is None  # Ctrl+Alt+L, unless one of the others has it
    assert args.echo is None


def test_talk_options(tmp_path: Path) -> None:
    args = build_parser().parse_args(
        ["talk", str(tmp_path), "--key", "win+f9", "--echo", "half-duplex"]
    )

    assert args.root == tmp_path.resolve()
    assert args.echo is EchoMode.HALF_DUPLEX


@pytest.mark.parametrize(
    ("argv", "reason"),
    [
        (["talk", "no/such/folder"], "is not a folder"),
        (["talk", "--key", "a"], "needs at least one of Ctrl"),
        (["talk", "--echo", "maybe"], "invalid"),
    ],
)
def test_bad_options_are_explained(
    argv: list[str], reason: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        build_parser().parse_args(argv)

    assert reason in capsys.readouterr().err


def test_talk_without_a_key_says_so(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)

    assert main(["talk"]) == 1
    assert "Set GEMINI_API_KEY" in capsys.readouterr().err


def test_talk_takes_a_trace_file(tmp_path: Path) -> None:
    args = build_parser().parse_args(["talk", "--trace", str(tmp_path / "t.jsonl")])

    assert args.trace == tmp_path / "t.jsonl"


def test_latency_prints_numbers_from_a_trace(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "t.jsonl"
    path.write_text(
        '{"ms": 0, "event": "end_turn"}\n{"ms": 700, "event": "first_audio"}\n', encoding="utf-8"
    )

    assert main(["latency", str(path)]) == 0
    out = capsys.readouterr().out
    assert "turns 1 (unanswered 0)" in out
    assert "p50=   1100" in out


@pytest.mark.parametrize("content", [None, "not json\n"])
def test_latency_explains_an_unreadable_trace(
    tmp_path: Path, content: str | None, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "t.jsonl"
    if content is not None:
        path.write_text(content, encoding="utf-8")

    assert main(["latency", str(path)]) == 1
    assert "cannot read" in capsys.readouterr().err


def test_notes_shows_where_they_are_and_what_they_say(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("APPDATA", str(tmp_path))
    file = tmp_path / "jarvis" / "notes.md"

    assert main(["notes", str(tmp_path)]) == 0
    assert "Nothing yet" in capsys.readouterr().out

    file.parent.mkdir()
    file.write_text(f"## You\n- Likes tea.\n\n## Project: {tmp_path}\n- Uses uv.\n")
    assert main(["notes", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert str(file) in out
    assert "About the user\n  - Likes tea." in out
    assert "About this project\n  - Uses uv." in out

    file.write_bytes(b"\xff\xfe\xe9")
    assert main(["notes"]) == 1
    assert "UTF-8" in capsys.readouterr().err


def test_the_keys_must_differ(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["talk", "--approve-key", "ctrl+alt+a"])
    assert "four different" in capsys.readouterr().err


def test_the_usual_look_key_gives_way_to_a_key_the_user_chose(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    assert main(["talk", "--key", "ctrl+alt+l"]) == 1
    assert "Set GEMINI_API_KEY" in capsys.readouterr().err  # it got past the keys
    with pytest.raises(SystemExit):
        main(["talk", "--key", "ctrl+alt+l", "--look-key", "ctrl+alt+l"])


def test_audit_shows_the_log_and_checks_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    log = AuditLog(tmp_path / "jarvis" / "audit.jsonl")
    log.append("approved", tool="open_link", shown="Open in your browser:\nhttps://example.com/")
    log.append("done", tool="open_link")
    log.append("screenshot", size="1920x1080")

    assert main(["audit"]) == 0
    shown = capsys.readouterr().out
    assert "open_link  Open in your browser:\\nhttps://example.com/" in shown
    assert "1920x1080" in shown
    assert main(["audit", "verify"]) == 0
    assert "3 lines, unbroken" in capsys.readouterr().out

    log.path.write_text(log.path.read_text().replace("example.com", "example.org"))
    assert main(["audit", "verify"]) == 1
    assert "PROBLEM: line 1 was changed" in capsys.readouterr().out


def test_the_wake_word_is_fetched_only_when_asked_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    asked: list[Path] = []

    def fetch(folder: Path, tell: Callable[[str], None], models: Models) -> None:
        assert models is WAKE
        assert "not commercial use" in capsys.readouterr().out  # the licence comes first
        asked.append(folder)
        if len(asked) == 2:
            raise ModelFilesError("no connection")

    monkeypatch.setattr(commands, "fetch", fetch)
    assert main(["wake"]) == 0
    assert asked == [tmp_path / "jarvis" / "models"]
    assert main(["wake"]) == 1
    assert "no connection" in capsys.readouterr().err


def test_without_it_talk_says_how_to_get_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    with pytest.raises(SetupError, match="jarvis wake"):
        talk.waiting_for_name()
