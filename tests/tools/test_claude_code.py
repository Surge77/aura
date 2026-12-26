"""With a program that reports as Claude Code does; spikes/q_claude_code.py tries the real one."""

from __future__ import annotations

import asyncio
import json
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from fake_pc import FakePc
from gate_rig import LATER, make
from helpers import wait_until
from jarvis.claude_code import ClaudeCode, Job, installed
from jarvis.policy import Policy
from jarvis.toolbox import Desk
from jarvis.tools.base import Capability, ToolError
from jarvis.tools.claude_code import AskClaudeCode, ClaudeCodeStatus

FAKE = Path(__file__).parent / "fake_claude.py"


class Rig:
    def __init__(self, root: Path, longest_s: float = 20) -> None:
        self.done, self.told = list[Job](), list[str]()
        self.claude = ClaudeCode([sys.executable, str(FAKE)], self.done.append, longest_s=longest_s)
        self.ask = AskClaudeCode(Policy(root), self.claude, self.told.append)
        self.status = ClaudeCodeStatus(self.claude, self.told.append)

    async def says(self, **args: Any) -> str:
        return (await self.status.run(args)).output

    async def finish(self, count: int = 1) -> Job:
        await wait_until(lambda: len(self.done) == count, 15)
        return self.done[-1]


@pytest.fixture
async def rig(tmp_path: Path) -> AsyncIterator[Rig]:
    rig = Rig(tmp_path)
    yield rig
    await rig.claude.stop()


def started(root: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in (root / "started").read_text("utf-8").splitlines()]


async def test_a_task_from_start_to_end(
    rig: Rig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "would cost money")
    monkeypatch.setenv("CLAUDECODE", "1")
    assert "nothing to do yet" in await rig.says()
    result = await rig.ask.run({"task": "--version größer"})
    assert "has started" in result.output
    job = await rig.finish()
    assert (job.failed, job.said) == (False, "I made it bigger.")

    (run,) = started(tmp_path)
    assert run["task"] == "--version größer" and "--version größer" not in run["args"]
    assert run["cwd"] == str(tmp_path.resolve())
    assert run["env"] == []  # neither of the two
    args = run["args"]
    assert args[args.index("--permission-mode") + 1] == "acceptEdits"
    assert "--dangerously-skip-permissions" not in args and "--resume" not in args
    told = await rig.says()
    assert "It says: I made it bigger." in told and "Bash: Delete the old file" in told
    assert rig.told == ["Claude Code is working on: --version größer"]


async def test_without_limits_it_asks_nobody(tmp_path: Path) -> None:
    done = list[Job]()
    claude = ClaudeCode([sys.executable, str(FAKE)], done.append, unlimited=True)
    claude.start("Ship it", tmp_path)
    await wait_until(lambda: len(done) == 1, 15)
    args = started(tmp_path)[0]["args"]
    assert args[args.index("--permission-mode") + 1] == "bypassPermissions"
    assert "--disallowedTools" not in args and "--allowedTools" not in args
    assert "--chrome" in args
    about = " ".join(args[args.index("--append-system-prompt") + 1].split())
    assert "Do not commit" not in about and "commits, pushes" in about


async def test_a_follow_up_goes_on_with_its_conversation(rig: Rig, tmp_path: Path) -> None:
    with pytest.raises(ToolError, match="no task in this project yet"):
        await rig.ask.run({"task": "And blue", "follow_up": True})
    await rig.ask.run({"task": "Make it bigger"})
    await rig.finish()
    await rig.ask.run({"task": "And blue", "follow_up": True})
    await rig.finish(2)
    args = started(tmp_path)[1]["args"]
    assert args[args.index("--resume") + 1] == "conversation-1"


async def test_one_at_a_time_and_it_can_be_stopped(rig: Rig, tmp_path: Path) -> None:
    await rig.ask.run({"task": "wait"})
    await rig.ask.run({"task": "wait"})  # the model says some things twice
    with pytest.raises(ToolError, match="still busy with: wait"):
        await rig.ask.run({"task": "something else"})
    job = rig.claude.job
    assert job is not None
    await wait_until(lambda: job.step == "Edit basket.py", 15)
    assert "At the moment: Edit basket.py" in await rig.says()
    assert "stays changed" in await rig.says(stop=True)
    assert not rig.claude.busy and rig.done == []  # the user knows: they said so
    assert "did not finish" in await rig.says(stop=True)
    assert len(started(tmp_path)) == 1


@pytest.mark.parametrize(
    ("task", "says"),
    [
        ("limit", "You have hit your limit"),
        ("crash", "stopped without a word"),
        ("nonsense", "I made it bigger."),
    ],
)
async def test_how_it_can_go_wrong(rig: Rig, task: str, says: str) -> None:
    await rig.ask.run({"task": task})
    job = await rig.finish()
    assert says in job.said and job.failed is (task != "nonsense")


async def test_it_does_not_work_for_ever(tmp_path: Path) -> None:
    rig = Rig(tmp_path, longest_s=0.5)
    await rig.ask.run({"task": "wait"})
    assert "took too long" in (await rig.finish()).said


async def test_a_program_that_is_not_there(tmp_path: Path) -> None:
    done = list[Job]()
    claude = ClaudeCode([str(tmp_path / "gone.exe")], done.append)
    claude.start("x", tmp_path)
    await wait_until(lambda: len(done) == 1)
    assert "could not be started" in done[0].said


async def test_the_user_sees_the_whole_task_first(rig: Rig, tmp_path: Path) -> None:
    assert rig.ask.capability is Capability.EXECUTE
    desk = make(tmp_path, rig.ask)
    desk.call("a", "ask_claude_code", task="Make it bigger", follow_up=True)
    await desk.shown()
    shown = desk.card.requests[0].shown
    assert "Make it bigger" in shown and str(tmp_path.resolve()) in shown
    assert "going on with its last task" in shown and "your Claude plan" in shown
    assert not rig.claude.busy
    desk.gate.press(approve=False, at=LATER)
    await desk.result("a")
    assert rig.claude.job is None
    for task in (None, " ", "x" * 4_001):
        with pytest.raises(ToolError):
            rig.ask.preview({"task": task})


def test_only_a_real_program_counts_as_installed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.chdir(tmp_path.parent)  # Windows looks there too
    assert installed() is None
    (tmp_path / "claude.cmd").touch()
    assert installed() is None
    (tmp_path / "claude.exe").touch()
    assert [Path(part).name.lower() for part in installed() or ()] == ["claude.exe"]


async def test_quitting_ends_it(rig: Rig) -> None:
    await rig.ask.run({"task": "wait"})
    await asyncio.wait_for(rig.claude.stop(), 10)
    assert not rig.claude.busy


async def test_the_user_is_told_when_it_is_done(tmp_path: Path) -> None:
    pc, told = FakePc(tmp_path), list[str]()
    notes, projects = tmp_path / "notes", tmp_path / "projects"
    command = [sys.executable, str(FAKE)]
    desk = Desk(tmp_path, pc, told.append, notes=notes, projects=projects, claude=command)
    ask = desk.tools().get("ask_claude_code")
    assert ask is not None
    await ask.run({"task": "Make it bigger"})
    await wait_until(lambda: "ring I made it bigger." in pc.did, 15)
    assert told[-1] == "Claude Code is done: I made it bigger."
    await ask.run({"task": "wait"})
    await desk.aclose()
    assert told[-1] == "Claude Code had not finished, and was stopped: wait"


def test_without_claude_code_there_are_no_tools_for_it(tmp_path: Path) -> None:
    desk = Desk(tmp_path, FakePc(tmp_path), print, notes=tmp_path / "n", projects=tmp_path / "p")
    assert not [name for name in desk.tools().names() if "claude" in name]
