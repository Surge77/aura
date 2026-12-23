"""The Traverse bench's own checks: a wrong answer must not count, and a right one must."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "bench"))

from links import right, summary
from tasks import NO_END

BENCH = Path(__file__).parent.parent / "bench"
CASES: dict[str, dict[str, Any]] = {
    case["id"]: case
    for case in map(json.loads, (BENCH / "links.jsonl").read_text("utf-8").splitlines())
}


def test_the_files_in_the_right_answers_exist() -> None:
    books = BENCH / "repos" / "books"
    words = " ".join(case["reference"] for case in CASES.values()).replace(",", " ").split()
    named = {word for word in words if word.startswith("src/")}
    assert named
    assert [name for name in named if not (books / name.rstrip(".")).is_file()] == []


@pytest.mark.parametrize("case", CASES.values(), ids=CASES)
def test_the_right_answer_counts_and_silence_does_not(case: dict[str, Any]) -> None:
    assert right(case, case["reference"])
    assert not right(case, "")
    assert not right(case, "I could not find that out.")


@pytest.mark.parametrize(
    ("case_id", "said"),
    [
        ("tax-users", "Only total.ts uses it."),  # not under its other name
        ("discount", "The cart, checkout and refunds routes."),
        ("client-routes", "Admin, books, cart, checkout, refunds and health."),
        ("money-tests", "The total and refund tests. The coupon test too."),
        ("format", "Two files: books.ts and receipt.ts."),
    ],
)
def test_too_little_or_too_much_does_not_count(case_id: str, said: str) -> None:
    assert not right(CASES[case_id], said)


def test_what_is_ruled_out_does_not_spoil_an_answer() -> None:
    said = "The cart.ts and checkout.ts routes. Refunds and admin don't use it."
    assert right(CASES["discount"], said)


def test_a_cut_off_conversation_is_not_counted() -> None:
    row: dict[str, Any] = {"ok": True, "problem": "", "calls": ["code_links {}"], "seconds": 4.0}
    row["prompt_tokens"] = [100, 50]
    counted = summary([row, {**row, "ok": False, "problem": "cut off: TimeoutError"}])
    assert (counted["asked"], counted["right"], counted["used_code_links"]) == (1, 1, 1)
    assert counted["median_prompt_tokens"] == 150
    endless = summary([row, {**row, "ok": False, "problem": NO_END}])
    assert (endless["asked"], endless["right"], endless["no_end"]) == (2, 1, 1)
    assert summary([]) == {"asked": 0}
