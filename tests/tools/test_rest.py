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
    with pytest.raises(ToolError, match="lock or sleep"):
        await Rest(FakePc(tmp_path), print).run({"action": "shutdown"})
