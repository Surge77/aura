from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from fake_pc import FakePc
from jarvis.pc import PcError, Volume
from jarvis.projects import Projects
from jarvis.timers import Timers
from jarvis.tools.base import ToolError
from jarvis.tools.pc import PcStatus, Sound

NOW = datetime(2026, 12, 22, 17, 40).astimezone()


async def test_status_says_it_all_in_one_go(tmp_path: Path) -> None:
    pc, timers = FakePc(tmp_path), Timers(lambda _: None, lambda: NOW)
    timers.set("tea", NOW + timedelta(minutes=4))
    projects = Projects(tmp_path / "projects.txt", tmp_path, lambda _: None)

    result = await PcStatus(pc, timers, projects, lambda: NOW).run({})

    assert result.output.splitlines() == [
        "It is Tuesday, 22 December 2026, 17:40.",
        "Battery 80%, in use.",
        "Volume 50%.",
        "Timer 'tea': 17:44, in 4 minutes.",
        f"Open project: {tmp_path.name}.",
    ]
    assert not result.untrusted
    timers.stop()


async def test_status_without_battery_or_speaker(tmp_path: Path) -> None:
    pc = FakePc(tmp_path, power=None, error=PcError("no speaker"))
    projects = Projects(tmp_path / "projects.txt", tmp_path, lambda _: None)
    result = await PcStatus(pc, Timers(lambda _: None), projects, lambda: NOW).run({})
    assert "No battery" in result.output
    assert "Volume" not in result.output


@pytest.mark.parametrize(
    ("args", "before", "after"),
    [
        ({"volume": 30}, Volume(50, False), Volume(30, False)),
        ({"volume": 30.0}, Volume(50, True), Volume(30, False)),
        ({"volume": 140}, Volume(50, False), Volume(100, False)),
        ({"change": 15}, Volume(50, True), Volume(65, False)),
        ({"change": -80}, Volume(50, False), Volume(0, False)),
        ({"mute": True}, Volume(50, False), Volume(50, True)),
        ({"mute": False}, Volume(50, True), Volume(50, False)),
        ({"mute": True, "volume": 20}, Volume(50, False), Volume(20, True)),
    ],
)
async def test_volume(
    tmp_path: Path, args: dict[str, object], before: Volume, after: Volume
) -> None:
    pc, shown = FakePc(tmp_path, level=before), list[str]()
    result = await Sound(pc, shown.append).run(args)
    assert pc.level == after
    assert shown == [result.output]
    assert result.output == f"Volume {after.percent}%{', muted' if after.muted else ''}."


async def test_media_keys(tmp_path: Path) -> None:
    pc = FakePc(tmp_path)
    assert (await Sound(pc, print).run({"media": "play_pause"})).output == "Pressed play/pause."
    assert pc.did == ["media play_pause"]
    assert pc.level == Volume(50, False)


@pytest.mark.parametrize(
    "args", [{}, {"media": "Ctrl+Alt+Y"}, {"volume": "loud"}, {"volume": True}, {"mute": "yes"}]
)
async def test_nothing_else_can_be_pressed_or_set(tmp_path: Path, args: dict[str, object]) -> None:
    pc = FakePc(tmp_path)
    with pytest.raises(ToolError):
        await Sound(pc, print).run(args)
    assert pc.did == []
    assert pc.level == Volume(50, False)


async def test_what_was_done_is_told_even_if_the_rest_fails(tmp_path: Path) -> None:
    pc, shown = FakePc(tmp_path, error=PcError("no speaker")), list[str]()
    with pytest.raises(ToolError, match=r"Pressed next\. no speaker"):
        await Sound(pc, shown.append).run({"media": "next", "change": 15})
    assert shown == ["Pressed next."]
    assert (await Sound(pc, print).run({"volume": 20})).output == "Volume changed."
    assert pc.level.percent == 20
