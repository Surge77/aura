from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from fake_pc import FakePc
from jarvis.pc import Thing, Window
from jarvis.tools.base import Capability, ToolError
from jarvis.tools.hands import Click, PressKeys, Scroll

THINGS = [
    Thing("Send", "text", 1, 1),
    Thing("Send", "button", 50, 60),
    Thing("Search mail", "field", 10, 20),
]


@pytest.fixture
def pc(tmp_path: Path) -> FakePc:
    windows = [Window(1, "Google Chrome", "chrome"), Window(2, "Notepad", "Notepad")]
    return FakePc(tmp_path, windows=windows, things=THINGS)


async def test_clicks_by_name_and_once(pc: FakePc) -> None:
    tool = Click(pc, print)
    assert "the button 'Send'" in (await tool.run({"on": "send"})).output
    assert "already" in (await tool.run({"on": "send"})).output
    await tool.run({"on": "search", "how": "double", "app": "chrome"})
    assert pc.did == ["click 50 60 left 1", "front 1", "click 10 20 left 2"]


async def test_clicks_by_place_in_the_picture(pc: FakePc) -> None:
    await Click(pc, print).run({"x": 500, "y": 1000, "how": "right"})
    assert pc.did == ["click 960 1080 right 1"]


@pytest.mark.parametrize(
    ("args", "says"),
    [
        ({"on": "Delete"}, "There is: Send; Search mail"),
        ({}, "Say what to click"),
        ({"x": 1200, "y": 1}, "from 0 to 1000"),
        ({"on": "Send", "how": "hard"}, "left, right, double"),
    ],
)
async def test_what_cannot_be_clicked(pc: FakePc, args: dict[str, Any], says: str) -> None:
    with pytest.raises(ToolError, match=says):
        await Click(pc, print).run(args)
    assert pc.did == []


async def test_keys(pc: FakePc) -> None:
    tool = PressKeys(pc, print)
    await tool.run({"keys": "ctrl+s", "app": "Notepad"})
    await tool.run({"keys": "down", "times": 99})
    assert pc.did == ["front 2", "keys ctrl+s 1", "keys down 30"]
    for args in ({"keys": "banana"}, {"keys": " "}, {"keys": "a", "times": 0}):
        with pytest.raises(ToolError):
            await tool.run(args)


async def test_scrolls_in_the_middle(pc: FakePc) -> None:
    tool = Scroll(pc)
    await tool.run({"direction": "down"})
    await tool.run({"direction": "up", "steps": 2})
    assert pc.did == ["scroll -5 960 540", "scroll 2 960 540"]
    with pytest.raises(ToolError):
        await tool.run({"direction": "left"})


def test_all_of_it_needs_the_limits_off(pc: FakePc) -> None:
    tools = (Click(pc, print), PressKeys(pc, print), Scroll(pc))
    assert {tool.capability for tool in tools} == {Capability.SYSTEM}
