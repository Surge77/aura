from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from fake_pc import FakePc
from jarvis.tools.base import ToolError
from jarvis.tools.rest import Rest


async def test_locks_at_once(tmp_path: Path) -> None:
    pc = FakePc(tmp_path)
    assert (await Rest(pc, print).run({"action": "lock"})).output == "It is locked."
    assert pc.did == ["lock"]


async def test_sleeps_once_and_after_it_has_said_so(tmp_path: Path) -> None:
    """A second call that ran after waking up would send the PC back to sleep."""
    pc = FakePc(tmp_path)
    tool = Rest(pc, print, soon_s=0.02)
    for _ in range(3):
        assert "in a few seconds" in (await tool.run({"action": "sleep"})).output
    assert pc.did == []
    await asyncio.sleep(0.2)
    assert pc.did == ["sleep"]


async def test_nothing_else(tmp_path: Path) -> None:
    tool = Rest(FakePc(tmp_path), print)
    with pytest.raises(ToolError, match="lock, sleep, cancel"):
        await tool.run({"action": "shut_down"})
    assert "cannot shut down" in tool.description


@pytest.mark.parametrize(("action", "did"), [("shut_down", "shut down"), ("restart", "restart")])
async def test_without_limits_it_turns_the_pc_off(tmp_path: Path, action: str, did: str) -> None:
    pc, told = FakePc(tmp_path), list[str]()
    tool = Rest(pc, told.append, off_s=0.02, off=True)
    await tool.run({"action": action})
    assert pc.did == [] and "in 0.02 seconds" in told[0]
    await asyncio.sleep(0.2)
    assert pc.did == [did]


async def test_the_user_can_still_say_stop(tmp_path: Path) -> None:
    pc = FakePc(tmp_path)
    tool = Rest(pc, print, off_s=0.05, off=True)
    with pytest.raises(ToolError, match="Nothing"):
        await tool.run({"action": "cancel"})
    await tool.run({"action": "shut_down"})
    assert "stays on" in (await tool.run({"action": "cancel"})).output
    await asyncio.sleep(0.2)
    assert pc.did == []
