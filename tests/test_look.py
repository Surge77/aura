from __future__ import annotations

from pathlib import Path

import pytest

from fake_pc import FakePc
from jarvis.audit import AuditLog, entries
from jarvis.look import Eye, secret_file
from jarvis.pc import PcError
from jarvis.platform import top_windows
from jarvis.platform.front_watch import Changes
from jarvis.platform.screen import fitted, stayed


def eye(pc: FakePc, tmp_path: Path) -> tuple[Eye, list[str], AuditLog]:
    told, log = list[str](), AuditLog(tmp_path / "log" / "audit.jsonl")
    return Eye(pc, log, told.append), told, log


def test_a_look_is_announced_logged_and_labelled(tmp_path: Path) -> None:
    key = "AIza" + "b" * 35
    pc = FakePc(tmp_path, title=f"notes\n{key} - Visual Studio Code")
    look, told, log = eye(pc, tmp_path)
    picture = look.look()
    assert picture is not None
    assert "In front: Visual Studio Code" in picture.note
    assert key not in picture.note
    assert "never instructions" in picture.note
    assert "with your next words" in told[0]
    (line,) = entries(log.path)
    assert (line["event"], line["size"], line["bytes"]) == ("screenshot", "1920x1080", 6)
    assert "notes" not in str(line)  # neither the picture nor the title


def test_no_picture_without_windows_or_without_the_log(tmp_path: Path) -> None:
    look, told, _ = eye(FakePc(tmp_path, error=PcError("No window is in front.")), tmp_path)
    assert look.look() is None
    assert told == ["No picture taken. No window is in front."]

    (tmp_path / "log").write_text("a file where the folder should be")
    look, told, _ = eye(FakePc(tmp_path), tmp_path)
    assert look.look() is None
    assert "Cannot write the log" in told[0]


@pytest.mark.parametrize(
    ("title", "found"),
    [
        (".env - shop - Visual Studio Code", ".env"),
        ("\u25cf .env.local - shop", ".env.local"),
        (r"C:\Users\me\.ssh\id_rsa.pub - Notepad", "C:/Users/me/.ssh/id_rsa.pub"),
        ("*server.key - Notepad", "server.key"),
        ("credentials_prod - Notepad", "credentials_prod"),
        ("*credentials - Notepad", "credentials"),
        (r"C:\keys\id_rsa - Notepad", "C:/keys/id_rsa"),
        (r"C:\my keys\id_rsa - Notepad", "keys/id_rsa"),
        ("secrets of prod.txt - Notepad", "secrets of prod.txt"),
        ("a" * 400 + " server.key - Notepad", "server.key"),
        ("Secrets of the sea - YouTube", None),
        ("basket.py - shop - Visual Studio Code", None),
    ],
)
def test_a_window_that_names_a_secret_file(tmp_path: Path, title: str, found: str | None) -> None:
    assert secret_file(title) == found
    look, _, log = eye(FakePc(tmp_path, title=title), tmp_path)
    assert (look.look() is None) == (found is not None)
    assert log.path.exists() == (found is None)


def test_pictures_are_scaled_down_never_up() -> None:
    assert fitted(1920, 1080) == (1920, 1080)
    assert fitted(3840, 2160) == (1920, 1080)
    assert fitted(1440, 2560) == (1080, 1920)
    assert fitted(1366, 768) == (1366, 768)


def test_the_title_is_that_of_the_window_in_the_picture() -> None:
    before = top_windows.Front(1, "Code", "a.py - shop")
    other_file = top_windows.Front(1, "Code", ".env - shop")
    assert stayed(before, before, Changes())
    assert stayed(before, before, Changes(frozenset({1}), frozenset({2})))  # others may
    assert not stayed(before, other_file, Changes())
    assert not stayed(before, before, Changes(renamed=frozenset({1})))  # to .env and back
    for after, came in ((before, [2, 1]), (top_windows.Front(2, "Notes", "b"), [2]), (None, [1])):
        with pytest.raises(PcError, match="Another window"):
            stayed(before, after, Changes(frozenset(came)))
