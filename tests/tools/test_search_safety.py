"""What a search may open, and that nobody can find out with it what a secret says."""

from __future__ import annotations

import os
import stat
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from aura.policy import Policy
from aura.redact import redact
from aura.tools import scan
from search_rig import FILES, git, run, write

KEY = "ghp_" + "a1B2" * 9


@pytest.fixture
def project(tmp_path: Path) -> Path:
    write(tmp_path / "proj", FILES)
    return tmp_path / "proj"


# --- what git says ----------------------------------------------------------------------------


async def test_what_git_ignores_is_left_out_unless_asked_for(project: Path) -> None:
    write(project, {".gitignore": "out/\n", "out/bundle.js": "with_tax", "new.py": "with_tax"})
    git(project, "init", "-q")
    git(project, "add", "src")
    result = await run(project, "with_tax")
    assert "out/bundle.js" not in result.output
    assert "new.py" in result.output  # not committed yet
    assert "out/bundle.js" in (await run(project, "with_tax", "out")).output


async def test_without_git_what_programs_make_is_left_out(project: Path) -> None:
    more = ("node_modules/a/i.js", ".venv/x.py", "dist/b.js", ".github/workflows/ci.yml")
    write(project, dict.fromkeys(more, "with_tax"))
    result = await run(project, "with_tax")
    assert ".github/workflows/ci.yml" in result.output
    assert "in 4 files; 4 files searched" in result.output


async def test_a_repository_that_makes_git_run_programs_is_searched_without_git(
    project: Path,
) -> None:
    write(project, {".gitignore": "ignored.py\n", "ignored.py": "with_tax\n"})
    git(project, "init", "-q")
    assert "ignored.py" not in (await run(project, "with_tax")).output
    ran = project.parent / "ran.txt"
    git(project, "config", "core.fsmonitor", f"echo x > '{ran.as_posix()}'")
    assert "ignored.py" in (await run(project, "with_tax")).output  # git was not asked
    assert not ran.exists()


async def test_a_repository_inside_is_mentioned_and_can_be_searched(project: Path) -> None:
    write(project, {"inner/a.py": "with_tax\n"})
    git(project, "init", "-q")
    git(project / "inner", "init", "-q")
    write(project, {"inner/b.py": "x\n"})
    git(project / "inner", "add", ".")
    who = ("-c", "user.name=x", "-c", "user.email=x@example.com")
    git(project / "inner", *who, "commit", "-qm", "x")
    result = await run(project, "with_tax")
    assert "1 folder with a repository of its own left out" in result.output
    assert "inner/a.py" in (await run(project, "with_tax", "inner")).output


async def test_what_a_planted_repository_names_outside_is_not_touched(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Looking at a file on another computer is enough to log in there."""
    touched: list[str] = []
    names = ["src/tax.py", "../outside.py", "//server/share/x", "\\\\server\\share\\x", "C:/x.py"]

    async def fake(*_: object) -> tuple[int, str, str]:
        return 0, "\0".join(names) + "\0", ""

    def in_file(_policy: Policy, _root: Path, name: str, _pattern: object) -> None:
        touched.append(name)

    monkeypatch.setattr("aura.tools.git._git", fake)
    monkeypatch.setattr(scan, "_in_file", in_file)
    await run(project, "with_tax")
    assert set(touched) == {"src/tax.py"}


# --- secrets ----------------------------------------------------------------------------------


@pytest.mark.parametrize("with_git", [True, False])
async def test_a_search_cannot_tell_a_right_guess_at_a_secret_from_a_wrong_one(
    project: Path, *, with_git: bool
) -> None:
    write(
        project,
        {
            ".env": "PASSWORD=tulip-harbour-93\n",
            "config/secrets.yml": "tulip-harbour-93\n",
            "src/config.py": f"TOKEN = '{KEY}'\n",
        },
    )
    if with_git:
        git(project, "init", "-q")
    for right, wrong in (("tulip-harbour-93", "tulip-harbour-94"), (KEY[:12], "ghp_a1B2a1B3")):
        said = [(await run(project, guess)).output.replace(guess, "?") for guess in (right, wrong)]
        assert said[0] == said[1]
        assert said[0].startswith("No file contains '?' (4 files searched")


async def test_a_line_is_shown_without_its_secret(project: Path) -> None:
    write(project, {"src/config.py": f"TOKEN = '{KEY}'\n"})
    result = await run(project, "token")
    assert "TOKEN = '[REDACTED]'" in result.output
    assert KEY not in result.output


async def test_names_of_secret_files_are_not_given_away(project: Path) -> None:
    write(project, {"deploy/id_rsa_prod": "x\n", "deploy/credentials.json": "{}\n"})
    result = await run(project, "deploy")
    assert result.output.startswith("No file contains 'deploy' (3 files searched")
    assert "In the names" not in result.output


async def test_what_the_policy_refuses_counts_as_a_file_without_it(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A folder that is a link can lead anywhere, and Windows lets git and us walk into some."""

    def nowhere(*_: object) -> bool:
        return False

    monkeypatch.setattr(scan, "_allowed", nowhere)
    result = await run(project, "with_tax")
    assert result.output.startswith("No file contains 'with_tax' (3 files searched")
    assert "In the names" not in (await run(project, "total")).output


@pytest.mark.parametrize("kind", [stat.S_IFLNK, stat.S_IFCHR])
async def test_a_link_or_a_device_is_not_opened(
    project: Path, monkeypatch: pytest.MonkeyPatch, kind: int
) -> None:
    """Not with a real link: Windows lets only some accounts create one."""
    really = os.lstat

    def lstat(path: Path | str) -> object:
        return SimpleNamespace(st_mode=kind) if Path(path).name == "tax.py" else really(path)

    monkeypatch.setattr(os, "lstat", lstat)
    result = await run(project, "with_tax")
    assert result.output.startswith("[3 lines in 2 files; 2 files searched]")


async def test_a_planted_line_does_not_stop_the_clock(project: Path) -> None:
    """While an expression is at work, nothing else in AURA is, the voice included."""
    write(project, {"trap.js": "{" + "a" * 400_000})
    started = time.monotonic()
    assert "trap.js" in (await run(project, "aa")).output
    assert time.monotonic() - started < 5


async def test_only_files_that_have_it_are_redacted(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Redaction takes longer than all the rest: 6,000 files would take a minute."""
    seen: list[str] = []

    def counting(text: str) -> object:
        seen.append(text)
        return redact(text)

    monkeypatch.setattr("aura.tools.fs.redact", counting)
    await run(project, "cents")
    assert len(seen) == 1
