"""The fixing bench: a repeated symptom is not a cause, and a request is not a deed."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "bench"))

from aura.audit import AuditLog
from fix_tests import ALLOWED, PROJECTS, after_edit
from text_rig import done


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


def test_only_what_was_done_counts(tmp_path: Path) -> None:
    log = AuditLog(tmp_path / "a.jsonl")
    for event, tool in [
        ("approved", "edit_file"),
        ("done", "edit_file"),
        ("refused", "run_tests"),
        ("done", "sound"),
    ]:
        log.append(event, tool=tool, call="c")
    ran = done(log.path)
    assert ran == ["edit_file", "sound"]
    assert "run_tests" not in after_edit(ran)
    assert {*ran} - ALLOWED == {"sound"}
