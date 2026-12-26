"""With the real PowerShell."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any

import pytest

from jarvis.policy import Policy
from jarvis.tools.base import Capability, ToolError
from jarvis.tools.command import RunCommand

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)


def make(root: Path, patience_s: float = 60) -> tuple[RunCommand, list[str]]:
    told = list[str]()
    tool = RunCommand(
        Policy(root, unlimited=True),
        lambda title, text: told.append(f"{title}: {text}"),
        patience_s=patience_s,
    )
    return tool, told


async def test_a_command_and_what_it_printed(tmp_path: Path) -> None:
    tool, told = make(tmp_path)
    (tmp_path / "sub").mkdir()
    done = await tool.run({"command": "'größer \"x\"'\n(Get-Location).Path", "folder": "sub"})
    assert done.output == f'Done.\ngrößer "x"\n{tmp_path.resolve() / "sub"}'
    assert done.untrusted and not done.error
    assert (
        "moment ago"
        in (
            await tool.run({"command": "'größer \"x\"'\n(Get-Location).Path", "folder": "sub"})
        ).output
    )
    assert told == []  # the model says it


async def test_one_that_fails_says_why(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "private")
    tool, _ = make(tmp_path)
    done = await tool.run({"command": '"key: $env:GEMINI_API_KEY."; Get-Item nowhere'})
    assert done.error and "key: ." in done.output and "nowhere" in done.output


async def test_a_long_one_goes_on_and_can_be_stopped(tmp_path: Path) -> None:
    tool, told = make(tmp_path, patience_s=0.05)
    with pytest.raises(ToolError, match="No command"):
        await tool.run({"running": "result"})
    assert "still running" in (await tool.run({"command": "'x'"})).output
    assert "still running" in (await tool.run({"running": "result"})).output
    async with asyncio.timeout(60):
        while not told:  # noqa: ASYNC110
            await asyncio.sleep(0.02)
    assert told == ["A command is done: 'x'"]
    assert (await tool.run({"running": "result"})).output == "Done.\nx"
    await tool.run({"command": "Start-Sleep 60"})
    assert "stopped" in (await tool.run({"running": "stop"})).output
    assert "was stopped" in (await tool.run({"running": "result"})).output
    assert len(told) == 1


async def test_quitting_stops_what_runs(tmp_path: Path) -> None:
    tool, _ = make(tmp_path, patience_s=0.05)
    await tool.run({"command": "Start-Sleep 60"})
    assert await asyncio.wait_for(tool.aclose(), 20) == ["Start-Sleep 60"]
    assert await tool.aclose() == []


@pytest.mark.parametrize(
    ("args", "says"),
    [
        ({}, "must be a PowerShell command"),
        ({"command": "x" * 9_000}, "too long"),
        ({"command": "dir", "folder": "gone"}, "no folder"),
        ({"command": "rm x"}, "delete_files"),
        ({"running": "maybe"}, "result or stop"),
    ],
)
async def test_what_is_not_run(tmp_path: Path, args: dict[str, Any], says: str) -> None:
    with pytest.raises(ToolError, match=says):
        await make(tmp_path)[0].run(args)


def test_the_log_shows_the_command(tmp_path: Path) -> None:
    tool, _ = make(tmp_path)
    assert tool.capability is Capability.SYSTEM
    assert "\ndir\n" in tool.preview({"command": " dir "})
    assert "stop" in tool.preview({"running": "stop"})
