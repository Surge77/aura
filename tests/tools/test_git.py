import shutil
import subprocess
from pathlib import Path

import pytest

from aura.policy import Policy
from aura.tools.git import GitStatus, summarize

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
