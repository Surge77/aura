from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from pathlib import Path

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
    with pytest.raises(TimerError, match="a year"):
        timers.set("x", NOON + timedelta(days=367))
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


def saved(path: Path, rung: list[Timer], clock: Clock) -> Timers:
    return Timers(rung.append, clock, path=path, look_s=0.005)


async def test_they_outlive_jarvis(tmp_path: Path) -> None:
    path, rung, clock = tmp_path / "jarvis" / "timers.json", list[Timer](), Clock()
    first = saved(path, rung, clock)
    assert first.restore() == []
    gym = first.set(
        "gym \u2013 \u0935\u094d\u092f\u093e\u092f\u093e\u092e", NOON + timedelta(days=3)
    )
    tea, call = (first.set(name, NOON + timedelta(minutes=5)) for name in ("tea", "call"))
    first.cancel("call")
    assert first.stop() == [tea, gym]

    clock.now = NOON + timedelta(hours=1)
    second = saved(path, rung, clock)
    assert second.restore() == [tea]  # due meanwhile, and told once
    assert second.running == [gym]
    second.stop()
    third = saved(path, rung, clock)
    assert third.restore() == [] and call not in third.running
    clock.now = NOON + timedelta(days=3)
    await wait_until(lambda: rung == [gym])
    await wait_until(lambda: "gym" not in path.read_text(encoding="utf-8"))
    third.stop()


async def test_a_reminder_that_cannot_be_kept_is_not_set(tmp_path: Path) -> None:
    (tmp_path / "jarvis").write_text("a file where the folder should be")
    timers = saved(tmp_path / "jarvis" / "timers.json", [], Clock())
    with pytest.raises(TimerError, match="Cannot save it"):
        timers.set("gym", NOON + timedelta(days=3))
    assert timers.running == []


@pytest.mark.parametrize("text", ["{", "{}", '["x"]', '[{"label": 1, "due": "2026-12-23"}]'])
async def test_an_unreadable_file_is_set_aside_not_lost(tmp_path: Path, text: str) -> None:
    path = tmp_path / "timers.json"
    path.write_text(text)
    timers = saved(path, [], Clock())
    with pytest.raises(TimerError, match=r"timers\.unreadable"):
        timers.restore()
    assert path.with_suffix(".unreadable").read_text() == text
    timers.set("tea", NOON + timedelta(minutes=5))
    assert len(timers.stop()) == 1


@pytest.mark.parametrize(
    ("days", "said"),
    [
        (0, "12:00"),
        (1, "12:00 tomorrow"),
        (-1, "12:00 yesterday"),
        (3, "12:00 on Friday, 25 December"),
        (10, "12:00 on Friday, 1 January 2027"),
    ],
)
def test_when_it_rings_is_said_as_people_say_it(days: int, said: str) -> None:
    assert Timer("x", NOON + timedelta(days=days)).when(NOON) == said
