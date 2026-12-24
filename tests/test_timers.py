from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

import pytest

from helpers import wait_until
from jarvis.timers import MAX_TIMERS, Timer, TimerError, Timers, local_now

NOON = datetime(2026, 12, 22, 12, 0).astimezone()


class Clock:
    def __init__(self) -> None:
        self.now = NOON

    def __call__(self) -> datetime:
        return self.now


async def test_a_timer_rings_once_and_is_gone() -> None:
    rung: list[Timer] = []
    timers = Timers(rung.append)
    timer = timers.set("tea", local_now() + timedelta(seconds=0.05))
    assert timers.running == [timer]

    await wait_until(lambda: rung == [timer])
    assert timers.running == []


async def test_it_follows_the_clock_not_the_time_slept() -> None:
    """A laptop that slept through it, or a clock that was put right."""
    clock, rung = Clock(), list[Timer]()
    timers = Timers(rung.append, clock, look_s=0.005)
    timer = timers.set("call", NOON + timedelta(hours=5))
    await asyncio.sleep(0.03)
    assert rung == []

    clock.now = NOON + timedelta(hours=6)
    await wait_until(lambda: rung == [timer])


async def test_cancelling() -> None:
    rung: list[Timer] = []
    timers = Timers(rung.append, Clock())
    with pytest.raises(TimerError, match="No timer"):
        timers.cancel(None)
    tea = timers.set("green tea", NOON + timedelta(minutes=3))
    assert timers.cancel(None) == tea

    tea = timers.set("green tea", NOON + timedelta(minutes=3))
    pizza = timers.set("pizza", NOON + timedelta(minutes=2))
    with pytest.raises(TimerError, match=r"pizza at 12:02; green tea at 12:03"):
        timers.cancel(None)
    assert timers.cancel("tea") == tea
    assert timers.stop() == [pizza]
    assert timers.running == []


async def test_limits() -> None:
    timers = Timers(lambda _: None, Clock())
    with pytest.raises(TimerError, match="passed"):
        timers.set("x", NOON)
    with pytest.raises(TimerError, match="24 hours"):
        timers.set("x", NOON + timedelta(hours=25))
    for n in range(MAX_TIMERS):
        timers.set(str(n), NOON + timedelta(minutes=1))
    timers.set("0", NOON + timedelta(minutes=1))  # the same one again is no other timer
    with pytest.raises(TimerError, match="already"):
        timers.set("one more", NOON + timedelta(minutes=1))
    assert len(timers.stop()) == MAX_TIMERS


async def test_two_timers_with_one_name_are_not_told_apart_by_guessing() -> None:
    timers = Timers(lambda _: None, Clock())
    for minutes in (3, 9):
        timers.set("tea", NOON + timedelta(minutes=minutes))
    with pytest.raises(TimerError, match=r"tea at 12:03; tea at 12:09"):
        timers.cancel("tea")
    assert len(timers.stop()) == 2
