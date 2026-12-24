"""The quota meter decides when Jarvis refuses a turn, so its arithmetic has to be exact."""

import math

import pytest

from jarvis.session.quota import QuotaMeter


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_sums_tokens_inside_the_window() -> None:
    clock = Clock()
    meter = QuotaMeter(1000, clock=clock)
    meter.record(300)
    clock.now += 30
    meter.record(200)

    assert meter.used() == 500
    assert meter.fraction() == 0.5


def test_tokens_leave_the_window_after_a_minute() -> None:
    clock = Clock()
    meter = QuotaMeter(1000, clock=clock)
    meter.record(300)
    clock.now += 30
    meter.record(200)
    clock.now += 30  # the first entry is exactly 60 s old

    assert meter.used() == 200


def test_ignores_zero_and_negative_counts() -> None:
    meter = QuotaMeter(1000, clock=Clock())
    meter.record(0)
    meter.record(-5)

    assert meter.used() == 0


def test_can_afford_counts_the_next_request() -> None:
    meter = QuotaMeter(1000, clock=Clock())
    meter.record(700)

    assert meter.can_afford(300)
    assert not meter.can_afford(301)


def test_wait_is_until_enough_old_entries_expire() -> None:
    clock = Clock()
    meter = QuotaMeter(1000, clock=clock)
    meter.record(400)  # expires at +60
    clock.now += 10
    meter.record(400)  # expires at +70
    clock.now += 10  # now +20

    assert meter.seconds_until_affordable(100) == 0.0
    # Needs 300 more room: the first entry (400) leaving is enough, 40 s from now.
    assert meter.seconds_until_affordable(500) == pytest.approx(40.0)
    # Needs 700 more room: both entries must leave; the second leaves 50 s from now.
    assert meter.seconds_until_affordable(900) == pytest.approx(50.0)


def test_a_request_bigger_than_the_cap_is_never_affordable() -> None:
    meter = QuotaMeter(1000, clock=Clock())

    assert meter.seconds_until_affordable(1001) == math.inf
    assert meter.seconds_until_affordable(1000) == 0.0


def test_a_request_of_exactly_the_cap_waits_for_an_empty_window() -> None:
    clock = Clock()
    meter = QuotaMeter(1000, clock=clock)
    meter.record(1)
    clock.now += 20

    assert meter.seconds_until_affordable(1000) == pytest.approx(40.0)


def test_limit_must_be_positive() -> None:
    with pytest.raises(ValueError, match="positive"):
        QuotaMeter(0)
