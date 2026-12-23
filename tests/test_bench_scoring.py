"""The bench judges answers by patterns. These answers were once judged wrongly."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "bench"))

from deictic import CASES, right


@pytest.mark.parametrize(
    ("name", "said", "expected"),
    [
        ("fix", "Convert percent with Decimal(str(percent)).", True),
        ("fix", "Convert the float to Decimal using its string, then divide by 100.", True),
        ("fix", "Wrap the number one hundred in Decimal('100') instead of a float.", False),
        ("fix", "Use Decimal(100) instead of 100 to fix the float error.", False),
        ("right-first", "Yes, the first test passes.", True),
        ("right-first", "Yes, the first test passes; the second does not pass.", True),
        ("right-first", "Yes, it passes but the second test fails.", True),
        ("right-first", "It does not pass.", False),
        ("right-first", "Yes, it passes but the other test fails.", True),
        ("right-first", "The first test has no output and does not pass.", False),
        ("right-first", "The first test runs but does not pass.", False),
        ("right-first", "Yes, the first test passes with no test failures.", True),
        ("right-first", "Yes, the first test passes without a failure.", True),
        ("right-first", "Yes, the first test does not fail.", True),
        ("right-first", "The first test shows no output but fails.", False),
        ("right-first", "It passes no longer: it does not pass and fails.", False),
        ("right-first", "Yes, the first test passes without any failures.", True),
        ("right-first", "The first test's pass condition is not satisfied.", False),
        ("right-first", "No, the first test does not pass.", False),
        ("small-print", "Call 1800 555 0142.", True),
        ("small-print", "Call 1800 999 0142.", False),
    ],
)
def test_an_answer_is_judged_by_what_it_says(name: str, said: str, expected: bool) -> None:
    (case,) = (case for case in CASES if case.name == name)
    assert right(case, said) is expected
