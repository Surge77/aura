"""A change and the tests after it, for one press of the key: nothing the user did not see runs,
and what was changed is told whatever becomes of the tests."""

from __future__ import annotations

import asyncio
import json
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from gate_rig import LATER, Desk, make
from helpers import wait_until
from jarvis.policy import Policy
from jarvis.tools import tests as module
from jarvis.tools.base import ToolResult
from jarvis.tools.edit import EditFile
from jarvis.tools.edit_and_test import EditAndTest
from jarvis.tools.tests import RunTests

FIX = {"path": "orders.py", "old": "> 14", "new": "> 10"}
REAL_TESTS_S = 30.0  # a real pytest has to start
NPM = {"path": "package.json", "old": "old.js", "new": "new.js"}


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "orders.py").write_text("def is_late(days):\n    return days > 14\n")
    (tmp_path / "test_orders.py").write_text(
        "from orders import is_late\n\n\ndef test_late():\n    assert is_late(11)\n"
    )

    def python(_: Path) -> list[str]:
        return [sys.executable]  # it has pytest

    monkeypatch.setattr(module, "_python", python)
    return tmp_path


def with_both(folder: Path, *, timeout_s: float = 60.0) -> Desk:
    policy = Policy(folder)
    tool = EditAndTest(EditFile(policy, lambda _: None), RunTests(policy))
    tool.timeout_s = timeout_s
    return make(folder, tool)


async def ask(desk: Desk, **args: Any) -> None:
    desk.call("c1", "edit_and_test", **args)
    await desk.shown()


def hanging(monkeypatch: pytest.MonkeyPatch) -> None:
    async def run(self: RunTests, args: Mapping[str, Any]) -> ToolResult:
        await asyncio.sleep(60)
        raise AssertionError

    monkeypatch.setattr(RunTests, "run", run)


async def test_one_press_changes_the_file_and_runs_the_tests(project: Path) -> None:
    desk = with_both(project)
    await ask(desk, **FIX, tests="test_orders.py", test_name="late")
    shown = desk.card.requests[0].shown
    assert "-    return days > 14\n+    return days > 10" in shown
    assert f"in {project.resolve() / 'orders.py'}\n\nand after that:\nRun the project's" in shown
    assert r"-k late .\test_orders.py" in shown
    assert "14" in (project / "orders.py").read_text()

    desk.gate.press(approve=True, at=LATER)
    result, _ = await desk.result("c1", REAL_TESTS_S)
    assert result["done"] == "Changed orders.py."
    assert "The tests passed (exit code 0)" in result["output"]
    assert "untrusted-data" in result["output"]
    assert "error" not in result
    assert desk.events() == ["approved", "half done", "done"]
    assert len(desk.card.requests) == 1


async def test_a_refusal_does_neither(project: Path) -> None:
    desk = with_both(project)
    await ask(desk, **FIX)
    desk.gate.press(approve=False, at=LATER)
    assert "refused it" in (await desk.result("c1"))[0]["error"]
    assert "14" in (project / "orders.py").read_text()
    assert desk.events() == ["denied"]


@pytest.mark.parametrize(
    ("args", "reason"),
    [
        ({"old": "> 15"}, "does not contain"),
        ({"path": "../orders.py"}, "outside the project"),
        ({"tests": "../elsewhere"}, "outside the project"),
        ({"test_name": "--rootdir=C:/"}, "must be words"),
        ({"runner": "npm"}, "no test script"),
    ],
)
async def test_the_checks_of_both_come_before_the_user_is_asked(
    project: Path, args: dict[str, str], reason: str
) -> None:
    desk = with_both(project)
    desk.call("c1", "edit_and_test", **{**FIX, **args})
    assert reason in (await desk.result("c1"))[0]["error"]
    assert desk.card.requests == []


async def test_a_file_changed_out_of_sight_stops_both(project: Path) -> None:
    desk = with_both(project)
    await ask(desk, **FIX)
    saved = "def is_late(days):\n    return days > 14\n\n\n\n\n# saved in the editor\n"
    (project / "orders.py").write_text(saved)
    desk.gate.press(approve=True, at=LATER)
    assert "something else now" in (await desk.result("c1"))[0]["error"]
    assert (project / "orders.py").read_text() == saved
    assert desk.events() == ["approved", "changed"]


async def test_a_change_to_the_test_command_does_not_run_it(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The card named the old script as what will run."""
    (project / "package.json").write_text(json.dumps({"scripts": {"test": "node old.js"}}))
    monkeypatch.setattr(module, "_npm", lambda: ("npm", "test"))
    hanging(monkeypatch)
    desk = with_both(project)
    await ask(desk, **NPM, runner="npm")
    assert "npm's test is: node old.js" in desk.card.requests[0].shown
    desk.gate.press(approve=True, at=LATER)
    result, _ = await desk.result("c1")
    assert result["done"] == "Changed package.json."
    assert "The tests were not run" in result["error"]
    assert desk.events() == ["approved", "half done", "failed"]


async def test_scripts_that_only_read_the_same_are_not_the_same(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A line break in a script can look like the start of the next one."""
    fake = "node a.js\nnpm's test is: node b.js"
    before = {"scripts": {"pretest": fake, "test": "node c.js"}}
    after = {"scripts": {"pretest": "node a.js", "test": "node b.js\nnpm's test is: node c.js"}}
    (project / "package.json").write_text(json.dumps(before))
    monkeypatch.setattr(module, "_npm", lambda: ("npm", "test"))
    hanging(monkeypatch)
    desk = with_both(project)
    args = {"path": "package.json", "old": json.dumps(before), "new": json.dumps(after)}
    await ask(desk, **args, runner="npm")
    tests = RunTests(Policy(project))
    seen = tests.preview({"runner": "npm"})
    desk.gate.press(approve=True, at=LATER)
    result, _ = await desk.result("c1")
    assert tests.preview({"runner": "npm"}) == seen
    assert "The tests were not run" in result["error"]


async def test_a_file_name_that_looks_like_a_key_is_not_sent(project: Path) -> None:
    key = "ghp_" + "a1B2" * 9
    (project / f"{key}.py").write_text("LIMIT = 14\n")
    desk = with_both(project)
    await ask(desk, path=f"{key}.py", old="14", new="10")
    desk.gate.press(approve=True, at=LATER)
    result, _ = await desk.result("c1", REAL_TESTS_S)
    assert result["done"].startswith("Changed ")
    assert key not in str(result)


async def test_a_change_that_leaves_no_tests_says_so(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (project / "package.json").write_text(json.dumps({"scripts": {"test": "node old.js"}}))
    monkeypatch.setattr(module, "_npm", lambda: ("npm", "test"))
    desk = with_both(project)
    await ask(desk, path="package.json", old='"test"', new='"tset"', runner="npm")
    desk.gate.press(approve=True, at=LATER)
    result, _ = await desk.result("c1")
    assert result["done"] == "Changed package.json."
    assert result["error"].startswith("The tests were not run: This project's package.json")


async def test_tests_that_take_too_long_do_not_hide_the_change(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hanging(monkeypatch)
    desk = with_both(project, timeout_s=0.1)
    await ask(desk, **FIX)
    desk.gate.press(approve=True, at=LATER)
    result, _ = await desk.result("c1")
    assert result["done"] == "Changed orders.py."
    assert "was stopped" in result["error"]
    assert "10" in (project / "orders.py").read_text()
    assert desk.events() == ["approved", "half done", "stopped"]


async def test_the_talk_key_stops_the_tests_and_the_model_hears_of_the_change(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hanging(monkeypatch)
    desk = with_both(project)
    await ask(desk, **FIX)
    desk.gate.press(approve=True, at=LATER)
    await wait_until(lambda: len(desk.events()) == 2)
    desk.dispatcher.abandon_all()
    result, silent = await desk.result("c1")
    assert silent
    assert result["error"].startswith("Changed orders.py. The rest was stopped")
    assert desk.events() == ["approved", "half done", "stopped"]


async def test_a_change_is_told_even_if_its_tests_ended_as_the_user_moved_on(project: Path) -> None:
    desk = with_both(project)
    await ask(desk, **FIX)
    run = desk.dispatcher._runs["c1"]  # pyright: ignore[reportPrivateUsage]
    desk.gate.press(approve=True, at=LATER)
    await wait_until(lambda: run.known or "done" in desk.events(), REAL_TESTS_S)
    desk.dispatcher.abandon_all()  # as good as at the same moment
    result, _ = await desk.result("c1")
    assert "Changed orders.py." in str(result)
