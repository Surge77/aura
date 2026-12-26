from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from fake_pc import FakePc
from jarvis.pc import Window
from jarvis.tools.base import ToolError
from jarvis.tools.tab import Tab

CODE = Window(1, "Visual Studio Code", "Code")
CHROME = Window(2, "Google Chrome", "chrome")
EDGE = Window(3, "Microsoft Edge", "msedge")


@pytest.fixture
def pc(tmp_path: Path) -> FakePc:
    tabs = {
        2: ["Inbox (3)", "Cats - YouTube", "Docs", "New Tab"],
        3: ["News and 2 more pages - Personal", "Shop"],
    }
    return FakePc(tmp_path, windows=[CODE, CHROME, EDGE], tabs=tabs)


def tool(pc: FakePc) -> Tab:
    return Tab(pc, print, pace=0)


async def run(pc: FakePc, **args: Any) -> str:
    return (await tool(pc).run(args)).output


async def test_the_tab_in_front_of_the_browser_used_last(pc: FakePc) -> None:
    assert await run(pc, action="close") == "The tab is closed."
    assert pc.did == ["front 2", "close tab Inbox (3)"]


async def test_a_tab_is_found_by_its_title(pc: FakePc) -> None:
    assert await run(pc, action="close", title="youtube") == "That tab is closed."
    assert pc.did[-1] == "close tab Cats - YouTube"
    assert await run(pc, action="show", title="Shop") == "That tab is in front."  # in Edge
    assert pc.windows[0] == EDGE
    assert pc.title_of(EDGE) == "Shop - Microsoft Edge"


async def test_if_it_is_not_there_nothing_has_moved(pc: FakePc) -> None:
    with pytest.raises(ToolError, match="No tab with 'spotify'"):
        await run(pc, action="close", title="spotify")
    assert not any(did.startswith("close") for did in pc.did)
    assert pc.tab == {2: 0, 3: 0}


async def test_the_name_of_the_browser_is_not_a_title(pc: FakePc) -> None:
    with pytest.raises(ToolError, match="No tab with 'google'"):
        await run(pc, action="close", title="google")


async def test_tabs_with_the_same_title(pc: FakePc) -> None:
    pc.windows, pc.tabs = [CHROME], {2: ["New Tab", "New Tab", "New Tab", "New Tab", "Recipes"]}
    assert await run(pc, action="show", title="recipes") == "That tab is in front."
    pc.tabs, pc.tab = {2: ["Mail"]}, {}
    with pytest.raises(ToolError, match="No tab"):
        await run(pc, action="show", title="recipes")


async def test_a_repeated_call_does_not_close_the_next_tab(pc: FakePc) -> None:
    """The model repeats a call that has worked, see close_app."""
    tab = tool(pc)
    await tab.run({"action": "close"})
    assert (await tab.run({"action": "close"})).output == "That is done already."
    assert len(pc.tabs[2]) == 3
    await tab.run({"action": "close", "count": 2})
    assert pc.tabs[2] == ["New Tab"]


async def test_what_makes_no_sense(pc: FakePc) -> None:
    for args, reason in (
        ({"action": "eat"}, "'action' must be"),
        ({"action": "show"}, "Say which tab"),
        ({"action": "close", "title": "..."}, "must be words"),
        ({"action": "new", "title": "youtube"}, "only for close and show"),
        ({"action": "close", "count": 0}, "'count'"),
        ({"action": "close", "browser": "firefox"}, "No window of 'firefox'"),
    ):
        with pytest.raises(ToolError, match=reason):
            await tool(pc).run(args)
    pc.windows = [CODE]  # Ctrl+W there closes a file
    with pytest.raises(ToolError, match="No browser is open"):
        await run(pc, action="close")
    assert not any("tab" in did for did in pc.did)
