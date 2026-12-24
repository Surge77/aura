"""The estimate against counts Gemini's own counter returned on 2026-12-22."""

import pytest

from jarvis.tokens import estimate_tokens


def test_a_digit_costs_as_much_as_a_word() -> None:
    assert estimate_tokens("return") == 1
    assert estimate_tokens("123456") == 6
    assert estimate_tokens("a = f(1)\n") == 7
    assert estimate_tokens("") == 0


@pytest.mark.parametrize("text", ["12:00:01 INFO request 829315951 ok\n" * 100, "x" * 6_000])
def test_it_grows_with_the_text(text: str) -> None:
    assert estimate_tokens(text * 2) == 2 * estimate_tokens(text)


def test_other_scripts_are_not_free() -> None:
    assert estimate_tokens("यह एक वाक्य है") >= 4
