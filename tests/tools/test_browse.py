"""The browser as tools: short tasks are answered at once, long ones ring when they are done."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest
from tests.fake_pc import FakePc

from jarvis.browser.chrome import Page
from jarvis.browser.errand import Errands
from jarvis.toolbox import Desk
from jarvis.tools.base import Capability, ToolError
from jarvis.tools.browse import BrowserTask, UseBrowser


class NoBrowser:
    fresh = False

    async def act(self, tool: str, args: Mapping[str, Any]) -> str:
        return ""

    async def page(self) -> Page:
        return Page("https://a.example/")

    async def close(self) -> None: ...


class Rig:
    def __init__(self, *, patience_s: float = 5) -> None:
        self.go_on = asyncio.Event()
        self.worked = True
        self.told: list[tuple[str, str]] = []
        self.said: list[str] = []
        self.errands = Errands(NoBrowser(), self.think, note=lambda _: None, looks_s=0)
        self.use = UseBrowser(self.errands, self.said.append, self.tell, patience_s=patience_s)
        self.task = BrowserTask(self.errands)

    def tell(self, title: str, text: str) -> None:
        self.told.append((title, text))

    async def think(self, talk: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        await self.go_on.wait()
        answer = {"answer": "It rains.", "worked": self.worked}
        return {"role": "model", "parts": [{"functionCall": {"name": "finish", "args": answer}}]}


async def test_a_short_task_is_answered_at_once() -> None:
    rig = Rig()
    rig.go_on.set()
    result = await rig.use.run({"task": "The weather"})
    assert "It rains." in result.output and result.untrusted and not result.error
    assert rig.told == []
    assert "It rains." in (await rig.task.run({})).output


async def test_a_long_one_tells_later() -> None:
    rig = Rig(patience_s=0.01)
    result = await rig.use.run({"task": "The weather"})
    assert "at work" in result.output and not result.untrusted
    assert "At work on: The weather" in (await rig.task.run({})).output
    assert "at work" in (await rig.use.run({"task": "The weather"})).output  # asked twice
    assert "Passed on" in (await rig.use.run({"task": "Also for tomorrow"})).output
    assert "Then the person said: Also for tomorrow" in (await rig.task.run({})).output
    rig.go_on.set()
    await asyncio.sleep(0.05)
    assert rig.told == [("The browser task is done", "It rains.")]


async def test_the_user_hears_the_end_even_if_the_call_was_cancelled() -> None:
    rig = Rig()
    call = asyncio.create_task(rig.use.run({"task": "The weather"}))
    await asyncio.sleep(0.01)
    call.cancel()
    await asyncio.wait([call])
    rig.go_on.set()
    await asyncio.sleep(0.05)
    assert rig.told == [("The browser task is done", "It rains.")]


async def test_one_that_fails_says_so() -> None:
    rig = Rig()
    rig.worked = False
    rig.go_on.set()
    result = await rig.use.run({"task": "The weather"})
    assert result.error and "did not work" in result.output


async def test_the_same_again_a_moment_later() -> None:
    rig = Rig()
    rig.go_on.set()
    await rig.use.run({"task": "The weather"})
    rig.worked = False
    assert "Done: It rains." in (await rig.use.run({"task": "The weather"})).output  # not redone
    await rig.use.run({"task": "The news"})
    rig.worked = True
    assert not (await rig.use.run({"task": "The news"})).error  # it had failed: tried again


async def test_stopped_before_it_began() -> None:
    rig = Rig()
    call = asyncio.create_task(rig.use.run({"task": "The weather"}))
    await asyncio.sleep(0)
    assert await rig.errands.stop()
    assert "stopped before it began" in (await call).output


async def test_a_step_that_was_cut_off_is_named() -> None:
    rig = Rig(patience_s=0.01)
    await rig.use.run({"task": "The weather"})
    assert rig.errands.last is not None
    rig.errands.last.trying = "Click the button 'Pay'"
    assert "may have been done or not: Click" in (await rig.task.run({"stop": True})).output


async def test_stop() -> None:
    rig = Rig(patience_s=0.01)
    assert "no task" in (await rig.task.run({"stop": True})).output
    await rig.use.run({"task": "The weather"})
    assert "Stopped" in (await rig.task.run({"stop": True})).output
    assert not rig.errands.busy


@pytest.mark.parametrize("task", [None, " ", 5, "a" * 2_001])
async def test_a_task_has_to_say_something(task: Any) -> None:
    with pytest.raises(ToolError):
        await Rig().use.run({"task": task})


@pytest.mark.parametrize("unlimited", [True, False])
async def test_it_is_only_there_without_limits(tmp_path: Path, unlimited: bool) -> None:
    rig, notes, projects = Rig(), tmp_path / "n.md", tmp_path / "p.txt"
    more: dict[str, Any] = {"unlimited": unlimited, "errands": rig.errands}
    desk = Desk(tmp_path, FakePc(tmp_path), print, notes=notes, projects=projects, **more)
    names = desk.tools().names()
    assert ("use_browser" in names, "browser_task" in names) == (unlimited, unlimited)
    assert rig.use.capability is Capability.SYSTEM
    await desk.aclose()
