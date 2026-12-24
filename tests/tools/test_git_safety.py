"""A repository that somebody else made can carry a config: git must not act on it."""

from __future__ import annotations

import asyncio
import hashlib
import shutil
import struct
import subprocess
from pathlib import Path

import pytest

from jarvis.policy import Policy
from jarvis.tools import git as tool
from jarvis.tools.environment import NO_FETCHING
from jarvis.tools.git import GitStatus, why_not_git

GIT = shutil.which("git") or "git"
pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")


def git(folder: Path, *args: str) -> None:
    subprocess.run([GIT, *args], cwd=folder, check=True, capture_output=True)  # noqa: S603


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    root.mkdir()
    (root / "a.txt").write_text("hello\n")
    git(root, "init", "-q")
    return root


def missing_ignore_file(root: Path) -> None:
    """An index in which `.gitignore` is not checked out and its object is not there, so git has
    to fetch it before it can say what is ignored."""
    name = b".gitignore"
    entry = struct.pack(">10I", 0, 0, 0, 0, 0, 0, 0o100644, 0, 0, 0)
    entry += bytes.fromhex("1234567890" * 4)
    entry += struct.pack(">HH", 0x4000 | len(name), 0x4000) + name
    entry += b"\0" * (8 - len(entry) % 8)
    data = b"DIRC" + struct.pack(">II", 3, 1) + entry
    (root / ".git" / "index").write_bytes(data + hashlib.sha1(data).digest())  # noqa: S324


@pytest.mark.parametrize("kept", [*NO_FETCHING, None])
async def test_git_fetches_nothing_with_a_program_the_config_names(
    repo: Path, monkeypatch: pytest.MonkeyPatch, kept: str | None
) -> None:
    """Either variable is enough: older versions of git know only the second."""
    ran = repo.parent / "ran.txt"
    with (repo / ".git" / "config").open("a", encoding="utf-8", newline="\n") as config:
        config.write(
            "[core]\n\trepositoryformatversion = 1\n[extensions]\n\tpartialClone = origin\n"
            '[remote "origin"]\n\turl = ./nowhere\n\tpromisor = true\n'
            f"\tuploadpack = \"echo x > '{ran.as_posix()}' ; false\"\n"
        )
    missing_ignore_file(repo)
    monkeypatch.setattr(tool, "NO_FETCHING", {kept: NO_FETCHING[kept]} if kept else {})
    await GitStatus(Policy(repo)).run({})
    assert ran.exists() is (kept is None)  # without them it does run: the trap works


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("core.excludesFile", "//server/share/ignore"),
        ("core.attributesFile", "\\\\server\\share\\attributes"),
        ("core.worktree", "//server/share/x"),
    ],
)
async def test_a_config_that_leads_to_another_computer_is_refused(
    repo: Path, key: str, value: str
) -> None:
    with (repo / ".git" / "config").open("a", encoding="utf-8", newline="\n") as config:
        section, name = key.split(".")
        config.write(f"[{section}]\n\t{name} = {value.replace(chr(92), chr(92) * 2)}\n")
    assert key.lower() in await why_not_git(repo)


async def test_an_address_to_fetch_from_is_fine(repo: Path) -> None:
    git(repo, "config", "remote.origin.url", "//server/share/repo.git")
    assert await why_not_git(repo) == ""


@pytest.mark.parametrize("pointer", ["objects/info/alternates", "commondir"])
async def test_a_repository_partly_on_another_computer_is_refused_before_git_starts(
    repo: Path, monkeypatch: pytest.MonkeyPatch, pointer: str
) -> None:
    async def never(*_: object) -> tuple[int, str, str]:
        raise AssertionError("git was started")

    monkeypatch.setattr(tool, "_git", never)
    (repo / ".git" / pointer).write_text("//server/share/objects\n")
    assert "another computer" in await why_not_git(repo)
    (repo / "inner").mkdir()
    assert "another computer" in await why_not_git(repo / "inner")


async def test_a_git_file_that_points_to_another_computer_is_refused(tmp_path: Path) -> None:
    (tmp_path / ".git").write_text("gitdir: \\\\server\\share\\repo\n")
    assert "another computer" in await why_not_git(tmp_path)


async def test_a_repository_about_another_folder_is_refused(repo: Path) -> None:
    """Else `git status` lists what is in there."""
    other = repo.parent / "elsewhere"
    other.mkdir()
    (other / "private-name.txt").write_text("x\n")
    git(repo, "config", "core.worktree", other.as_posix())
    result = await GitStatus(Policy(repo)).run({})
    assert "private-name" not in result.output
    assert "another folder" in result.output
    git(repo, "config", "core.worktree", "..")  # what a submodule says of itself
    assert "a.txt" in (await GitStatus(Policy(repo)).run({})).output


async def test_git_ends_with_the_question(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    killed: list[bool] = []

    class Slow:
        returncode = None

        async def communicate(self) -> tuple[bytes, bytes]:
            await asyncio.sleep(60)
            return b"", b""

        def kill(self) -> None:
            killed.append(True)

        async def wait(self) -> int:
            return 1

    async def start(*_: object, **__: object) -> Slow:
        return Slow()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", start)
    task = asyncio.create_task(GitStatus(Policy(repo)).run({}))
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert killed == [True]
