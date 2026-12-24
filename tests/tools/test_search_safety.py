"""What a search may open, and that nobody can find out with it what a secret says."""

from __future__ import annotations

import _winapi
import os
import stat
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from jarvis.policy import Policy
from jarvis.redact import redact
from jarvis.tools import scan
from jarvis.tools.fs import MAX_FILE_BYTES, ReadFile, load
from search_rig import FILES, git, run, write

KEY = "ghp_" + "a1B2" * 9


@pytest.fixture
def project(tmp_path: Path) -> Path:
    write(tmp_path / "proj", FILES)
    return tmp_path / "proj"


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    names: list[str] = []

    def loading(path: Path) -> tuple[str, bool] | None:
        names.append(path.name)
        return load(path)

    monkeypatch.setattr(scan, "load", loading)
    return names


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
    names += [".env ", ".env.", ".env::$DATA", "src/key.pem:x", "x/" * 600]  # all of them open .env

    async def fake(*_: object) -> tuple[int, str, str]:
        return 0, "\0".join(names) + "\0", ""

    def in_file(_policy: Policy, _root: Path, name: str, _pattern: object) -> None:
        touched.append(name)

    monkeypatch.setattr("jarvis.tools.git._git", fake)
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
            ".env": "PASSWORD=tulip-harbour-93\r\n",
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


async def test_what_stands_for_a_secret_matches_nothing(project: Path) -> None:
    """Else the answer depends on whether the secret happens to have the same letters."""
    said: list[str] = []
    for key in ("ghp_ACT" + "z" * 33, "ghp_" + "z" * 36):
        write(project, {"src/config.py": f"TOKEN = '{key}'  # exact\n", "src/x.py": f"'{key}'\n"})
        said += [(await run(project, guess)).output for guess in ("act", "RED", "[redacted]")]
    assert said[:3] == said[3:]
    assert "1 line in 1 file" in said[0]
    assert "TOKEN = '[REDACTED]'  # exact" in said[0]
    assert "contains 'RED'" in said[1]


async def test_half_a_key_at_the_end_of_what_is_read_is_not_shown(project: Path) -> None:
    start = '{"a": "' + "x" * (MAX_FILE_BYTES - 40) + '", "apiKey": "'
    write(project, {"one.json": f'{start}{KEY}"}}'})
    result = await run(project, "apiKey", "one.json")
    assert "ghp_" not in result.output
    read = await ReadFile(Policy(project)).run({"path": "one.json", "find": "ghp_a1"})
    assert "does not contain" in read.output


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

    monkeypatch.setattr(scan._Places, "real", nowhere)  # pyright: ignore[reportPrivateUsage]
    result = await run(project, "with_tax")
    assert result.output.startswith("No file contains 'with_tax' (3 files searched")
    assert "In the names" not in (await run(project, "total")).output


@pytest.mark.parametrize("with_git", [True, False])
async def test_what_lies_behind_a_junction_is_not_opened(
    project: Path, opened: list[str], monkeypatch: pytest.MonkeyPatch, *, with_git: bool
) -> None:
    """Anybody can create one, and a planted list of files can name what is behind it."""
    write(project.parent / "outside", {"private.txt": "with_tax\n"})
    _winapi.CreateJunction(str(project.parent / "outside"), str(project / "junction"))
    if with_git:
        git(project, "init", "-q")

        async def listed(*_: object) -> list[str]:
            return [*FILES, "junction/private.txt"]

        monkeypatch.setattr("jarvis.tools.search.listed_files", listed)
    result = await run(project, "with_tax")
    assert "3 files searched" in result.output
    assert sorted(opened) == ["README.md", "tax.py", "total.py"]
    walked = scan.files_in(project.resolve(), project.resolve(), None, scan.Limit(9))
    assert sorted(walked) == sorted(FILES)


async def test_the_short_name_windows_has_for_a_file_is_not_opened(
    project: Path, opened: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Some drives have them: then ENV~1 is .env."""
    write(project, {"ENV~1": "with_tax\n", "notes~1.txt": "with_tax\n", ".env": "x\n"})
    really = Policy.resolve

    def resolve(policy: Policy, path: str) -> Path:
        return really(policy, "src/tax.py" if path == "ENV~1" else path)

    monkeypatch.setattr(Policy, "resolve", resolve)
    result = await run(project, "with_tax")
    assert "ENV~1" not in result.output
    assert "ENV~1" not in opened
    assert "notes~1.txt" in result.output


async def test_a_planted_list_of_names_does_not_outlast_the_limit(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def listed(*_: object) -> list[str]:
        return [f"nowhere{n}/with_tax{n}.py" for n in range(20_000)]

    monkeypatch.setattr("jarvis.tools.search.listed_files", listed)
    started = time.monotonic()
    await run(project, "with_tax", time_limit_s=0.2)
    assert time.monotonic() - started < 4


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
    """While an expression is at work, nothing else in Jarvis is, the voice included."""
    write(project, {"trap.js": "{" + "a" * 400_000})
    started = time.monotonic()
    assert "trap.js" in (await run(project, "aa")).output
    assert time.monotonic() - started < 5


async def test_a_hundred_words_are_not_tried_in_every_spelling(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tried: list[str] = []

    def looking(*args: Any) -> scan.Found:
        tried.append(args[2].pattern)
        return scan.look(*args)

    monkeypatch.setattr("jarvis.tools.search.look", looking)
    await run(project, "a b c d e f g h")
    await run(project, "a " * 99)
    assert len(tried) == 3


async def test_only_files_that_have_it_are_redacted(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Redaction takes longer than all the rest: 6,000 files would take a minute."""
    seen: list[str] = []

    def counting(text: str) -> object:
        seen.append(text)
        return redact(text)

    monkeypatch.setattr("jarvis.tools.fs.redact", counting)
    await run(project, "cents")
    assert len(seen) == 1
