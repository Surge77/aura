from __future__ import annotations

from pathlib import Path

import pytest

from aura.audio.echo import EchoMode
from aura.cli import build_parser, main


def test_talk_defaults_to_this_folder_and_key() -> None:
    args = build_parser().parse_args(["talk"])

    assert args.root == Path.cwd()
    assert str(args.key) == "Ctrl+Alt+A"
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
