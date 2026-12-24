import shutil
import subprocess
from pathlib import Path

import pytest

from jarvis.policy import Policy
from jarvis.tools.git import GitStatus, risky_repo_keys, summarize

GIT = shutil.which("git")
needs_git = pytest.mark.skipif(GIT is None, reason="git not installed")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    assert GIT is not None
    subprocess.run([GIT, "init", "-q", "-b", "main"], cwd=tmp_path, check=True)  # noqa: S603
    (tmp_path / "a.py").write_text("x = 1\n")
    return tmp_path


def test_summarize_groups_changes_and_hides_secrets() -> None:
    porcelain = (
        "## main...origin/main [ahead 1]\n"
        " M src/app.py\n"
        "M  src/staged.py\n"
        "?? new.py\n"
        "?? .env\n"
        "R  old.py -> renamed.py\n"
    )
    text = summarize(porcelain)
    assert "branch: main" in text
    assert "modified: src/app.py" in text
    assert "staged: src/staged.py, renamed.py" in text
    assert "untracked: new.py" in text
    assert ".env" not in text


def test_summarize_clean_tree() -> None:
    assert summarize("## main\n") == "branch: main\nworking tree clean"


def test_summarize_repository_with_no_commits() -> None:
    assert summarize("## No commits yet on main\n").startswith("branch: main")


@needs_git
async def test_git_status_on_a_real_repository(repo: Path) -> None:
    result = await GitStatus(Policy(repo)).run({})

    assert not result.error
    assert "branch: main" in result.output
    assert "untracked: a.py" in result.output


@needs_git
async def test_git_status_outside_a_repository_reports_an_error(tmp_path: Path) -> None:
    result = await GitStatus(Policy(tmp_path)).run({})
    assert result.error


def _set(repo: Path, key: str, value: str) -> None:
    assert GIT is not None
    subprocess.run([GIT, "config", key, value], cwd=repo, check=True)  # noqa: S603


@needs_git
async def test_repo_config_that_runs_a_program_is_refused_and_never_runs(
    repo: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    marker = tmp_path_factory.mktemp("marker") / "ran"
    hook = repo / "hook.sh"
    hook.write_text(f"#!/bin/sh\necho ran > '{marker.as_posix()}'\n")
    _set(repo, "core.fsmonitor", f"sh '{hook.as_posix()}'")

    result = await GitStatus(Policy(repo)).run({})

    assert result.error
    assert "core.fsmonitor" in result.output
    assert not marker.exists()


@needs_git
@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("filter.evil.clean", "sh evil.sh"),
        ("diff.evil.textconv", "sh evil.sh"),
        ("include.path", "../shared.gitconfig"),
        ("core.pager", "sh evil.sh"),
    ],
)
async def test_other_command_running_keys_are_refused(repo: Path, key: str, value: str) -> None:
    _set(repo, key, value)
    result = await GitStatus(Policy(repo)).run({})
    assert result.error
    assert key in result.output


def test_only_repository_scopes_are_checked() -> None:
    listing = (
        "system\0filter.lfs.clean\0"
        "global\0core.editor\0"
        "local\0core.fsmonitor\0"
        "worktree\0diff.x.textconv\0"
        "local\0user.name\0"
    )
    assert risky_repo_keys(listing) == ["core.fsmonitor", "diff.x.textconv"]


def test_line_separator_characters_cannot_split_a_key() -> None:
    # str.splitlines() would split on U+2028 and hide the key; NUL parsing does not.
    listing = "local\0filter.a\u2028b.clean\0"
    assert risky_repo_keys(listing) == ["filter.a\u2028b.clean"]


@needs_git
async def test_unicode_line_separator_in_a_filter_name_is_still_refused(repo: Path) -> None:
    _set(repo, "filter.a\u2028b.clean", "sh evil.sh")
    result = await GitStatus(Policy(repo)).run({})
    assert result.error
