from __future__ import annotations

from datetime import datetime

import pytest

from jarvis.timers import Timers
from jarvis.tools.base import ToolError
from jarvis.tools.timer import CancelTimer, SetTimer

NOW = datetime(2026, 12, 22, 17, 40).astimezone()


async def test_in_minutes_and_at_a_time() -> None:
    shown: list[str] = []
    timers = Timers(lambda _: None, lambda: NOW)
    tool = SetTimer(timers, shown.append, lambda: NOW)

    assert "17:52" in (await tool.run({"label": " green \n tea ", "minutes": 12})).output
    assert "18:05" in (await tool.run({"label": "call", "at": "18:05"})).output
    assert "09:00 tomorrow" in (await tool.run({"label": "gym", "at": "9:00"})).output
    assert [t.label for t in timers.running] == ["green tea", "call", "gym"]
    assert shown[0] == "Timer set for 17:52:00: green tea"

    cancelled = await CancelTimer(timers, shown.append).run({"label": "tea"})
    assert cancelled.output == "Cancelled: green tea."
    timers.stop()


@pytest.mark.parametrize(
    "when",
    [
        {},
        {"minutes": 5, "at": "18:00"},
        {"minutes": "5"},
        {"minutes": True},
        {"minutes": 0},
        {"minutes": float("nan")},
        {"minutes": 1e300},
        {"minutes": 24 * 60 + 1},
        {"at": "25:00"},
        {"at": "6 pm"},
        {"at": 18},
    ],
)
async def test_what_makes_no_sense_is_explained(when: dict[str, object]) -> None:
    timers = Timers(lambda _: None, lambda: NOW)
    with pytest.raises(ToolError):
        await SetTimer(timers, print, lambda: NOW).run({"label": "x", **when})
    with pytest.raises(ToolError, match="No timer"):
        await CancelTimer(timers, print).run({})
