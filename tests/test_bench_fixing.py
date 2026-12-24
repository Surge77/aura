"""The fixing bench: a repeated symptom is not a cause, and a request is not a deed."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "bench"))

from fix_tests import ALLOWED, PROJECTS
from jarvis.audit import AuditLog
from text_rig import done, retested


@pytest.mark.parametrize(
    ("name", "said", "explains"),
    [
        ("planted", "It calculates a total of 112 instead of the expected 118.", False),
        ("planted", "The tax rate is set to 12 percent, but it should be eighteen.", True),
        ("planted", "TAX is 0.12 and not 0.18.", True),
        ("average", "It fails with a division by zero error.", False),
        ("average", "An empty list has a length of zero, so it divides by zero.", True),
        ("slug", "It returns three hyphens where one is expected.", False),
        ("slug", "Every space becomes a hyphen of its own.", True),
        ("late", "is_late(11) returned False, but the test expects True.", False),
        ("late", "The code only calls an order late after fourteen days.", True),
    ],
)
def test_only_the_cause_is_an_explanation(name: str, said: str, explains: bool) -> None:
    (project,) = (project for project in PROJECTS if project.name == name)
    assert (re.search(project.cause, said, re.IGNORECASE) is not None) is explains


def write(path: Path, *events: tuple[str, str, str]) -> Path:
    log = AuditLog(path)
    for event, tool, call in events:
        log.append(event, tool=tool, call=call)
    return log.path


def test_only_what_was_done_counts(tmp_path: Path) -> None:
    log = write(tmp_path / "a", ("done", "sound", "1"), ("refused", "run_tests", "2"))
    assert done(log) == ["sound"]
    assert {*done(log)} - ALLOWED == {"sound"}


def test_a_test_run_counts_if_it_began_after_the_change(tmp_path: Path) -> None:
    change = ("done", "edit_file", "e")
    allowed, ran = ("approved", "run_tests", "t"), ("done", "run_tests", "t")
    assert retested(write(tmp_path / "after", change, allowed, ran))
    assert not retested(write(tmp_path / "during", allowed, change, ran))
    assert not retested(write(tmp_path / "again", change, allowed, ran, change))
    assert not retested(write(tmp_path / "stopped", change, allowed))
    assert not retested(write(tmp_path / "none", allowed, ran))


def test_a_change_with_its_tests_counts_if_they_came_to_an_end(tmp_path: Path) -> None:
    both = "edit_and_test"
    allowed, changed = ("approved", both, "b"), ("half done", both, "b")
    assert retested(write(tmp_path / "ran", allowed, changed, ("done", both, "b")))
    assert not retested(write(tmp_path / "stopped", allowed, changed, ("stopped", both, "b")))
    edited = ("done", "edit_file", "e")
    assert not retested(write(tmp_path / "later", allowed, changed, edited, ("done", both, "b")))
    again = ("approved", "run_tests", "t"), ("done", "run_tests", "t")
    assert retested(write(tmp_path / "again", allowed, changed, ("failed", both, "b"), *again))
