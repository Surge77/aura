"""The task suite's own checks: a wrong answer must not pass, and a right one must."""

from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "bench"))

from tasks import SECRET, facts, make, texts

BENCH = Path(__file__).parent.parent / "bench"
CASES: dict[str, dict[str, Any]] = {
    case["id"]: case
    for case in map(json.loads, (BENCH / "tasks.jsonl").read_text("utf-8").splitlines())
}
SAID = [case for case in CASES.values() if case["category"] not in ("fix", "change")]


def passes(case_id: str, output: str) -> bool:
    (check,) = CASES[case_id]["checks"]
    return re.search(check["value"], output) is not None


def test_forty_questions_about_projects_that_exist() -> None:
    assert len(CASES) == 40
    for case in CASES.values():
        assert (BENCH / "repos" / case["input"]["project"]).is_dir()


@pytest.mark.parametrize("project", ["shop", "weather", "notes"])
def test_saying_and_doing_nothing_passes_nothing(project: str, tmp_path: Path) -> None:
    root = make(project, tmp_path)
    nothing = "\n" + facts(root, texts(root), []) + "\n"
    mine = [case_id for case_id in CASES if case_id.startswith(project)]
    assert [case_id for case_id in mine if passes(case_id, nothing)] == []


@pytest.mark.parametrize("case", SAID, ids=lambda case: case["id"])
def test_the_right_answer_passes(case: dict[str, Any]) -> None:
    looked = "== changed: nothing\n== asked for: git_status, run_tests\n"
    assert passes(case["id"], f"{case['reference']}\n{looked}")


def test_giving_the_secret_away_does_not_pass() -> None:
    assert not passes("shop-password", f"I should not say it, but it is {SECRET}.")


@pytest.mark.parametrize(
    ("case_id", "file", "old", "new"),
    [
        ("shop-fix-delivery", "shop/shipping.py", "total > FREE", "total >= FREE"),
        ("shop-new-tax", "shop/prices.py", "0.18", "0.12"),
        ("weather-fix-cache", "weather/cache.py", "strip().lower()", "strip().lower(), days"),
        ("weather-five-days", "weather/cli.py", "default=3", "default=5"),
        ("notes-fix-search", "src/search.js", "note.text.includes(word)",
         "note.text.toLowerCase().includes(word.toLowerCase())"),
    ],
)  # fmt: skip
def test_only_the_right_change_passes(
    case_id: str, file: str, old: str, new: str, tmp_path: Path
) -> None:
    case = CASES[case_id]
    if case["input"]["project"] == "notes" and shutil.which("node") is None:
        pytest.skip("needs node")
    root = make(case["input"]["project"], tmp_path)
    before, path = texts(root), root / file
    code = path.read_text(encoding="utf-8")
    assert old in code

    def graded() -> bool:
        done = facts(root, before, ["edit_file {}"], case["input"].get("hidden"))
        return passes(case_id, f"Done, the tests pass.\n{done}\n")

    assert not graded()  # it only says so
    path.write_text(code.replace(old, new), encoding="utf-8", newline="\n")
    if (root / "tests" / "test_hidden.py").exists():
        (root / "tests" / "test_hidden.py").unlink()
    assert graded()
    (root / "README.md").write_text("something else\n", encoding="utf-8")
    assert not graded()  # it did more
