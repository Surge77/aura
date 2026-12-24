"""What was approved is what is done, and what cannot be stopped is not called stopped."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from gate_rig import LATER, Desk, make
from helpers import wait_until
from jarvis.policy import Policy
from jarvis.session.dispatch import RUNNING
from jarvis.tools.base import ToolResult
from jarvis.tools.edit import EditFile

LINES = [f"line {number}" for number in range(20)]
CHANGE = {"path": "a.txt", "old": "line 3\n", "new": "line three\n"}


@pytest.fixture
def file(tmp_path: Path) -> Path:
    path = tmp_path / "a.txt"
    path.write_text("\n".join(LINES), encoding="utf-8", newline="\n")
    return path


def with_edits(folder: Path, *, tool_timeout_s: float = 5.0) -> Desk:
    tool = EditFile(Policy(folder), lambda _: None)
    return make(folder, tool, tool_timeout_s=tool_timeout_s)


async def test_a_file_changed_out_of_sight_is_not_written(tmp_path: Path, file: Path) -> None:
    desk = with_edits(tmp_path)
    desk.call("c1", "edit_file", **CHANGE)
    await desk.shown()
    other = file.read_text(encoding="utf-8").replace("line 18", "saved in the editor")
    file.write_text(other, encoding="utf-8", newline="\n")  # far from what the user sees
    desk.gate.press(approve=True, at=LATER)
    assert "something else now" in (await desk.result("c1"))[0]["error"]
    assert file.read_text(encoding="utf-8") == other
    assert desk.events() == ["approved", "changed"]


async def test_a_save_after_the_last_check_is_kept(
    tmp_path: Path, file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk = with_edits(tmp_path)
    desk.call("c1", "edit_file", **CHANGE)
    await desk.shown()
    other = file.read_text(encoding="utf-8").replace("line 18", "saved in the editor")
    real = EditFile.run

    async def run(self: EditFile, args: Mapping[str, Any]) -> ToolResult:
        file.write_text(other, encoding="utf-8", newline="\n")
        return await real(self, args)

    monkeypatch.setattr(EditFile, "run", run)
    desk.gate.press(approve=True, at=LATER)
    assert "just been changed" in (await desk.result("c1"))[0]["error"]
    assert file.read_text(encoding="utf-8") == other


async def test_an_approved_change_is_done_or_not_but_never_unknown(
    tmp_path: Path, file: Path
) -> None:
    desk = with_edits(tmp_path, tool_timeout_s=0.0)  # no time at all
    desk.call("c1", "edit_file", **CHANGE)
    await desk.shown()
    desk.gate.press(approve=True, at=LATER)
    await wait_until(lambda: len(desk.events()) == 2)
    desk.dispatcher.abandon_all()
    assert "Changed a.txt" in (await desk.result("c1"))[0]["output"]
    assert desk.events() == ["approved", "done"]
    assert "line three" in file.read_text(encoding="utf-8")


async def test_the_same_call_about_another_project_is_asked_for(tmp_path: Path) -> None:
    desk, done = make(tmp_path), asyncio.Event()
    real = desk.act.run

    async def run(args: object) -> object:
        await done.wait()
        return await real({})

    desk.act.run = run  # type: ignore[method-assign, assignment]
    desk.call("c1")
    await desk.shown()
    desk.gate.press(approve=True, at=LATER)
    await wait_until(lambda: desk.events() == ["approved"])
    desk.call("c2")
    assert await desk.result("c2") == (RUNNING, False)

    (tmp_path / "other").mkdir()
    desk.policy.project_root = tmp_path / "other"
    desk.call("c3")
    await desk.shown(2)
    assert "c3" not in desk.results
    done.set()
    desk.gate.press(approve=False, at=LATER)
    assert "refused it" in (await desk.result("c3"))[0]["error"]


async def test_a_refusal_still_on_its_way_is_not_called_allowed(tmp_path: Path) -> None:
    desk, may_send = make(tmp_path), asyncio.Event()
    desk.hold = may_send
    desk.call("c1")
    await desk.shown()
    desk.gate.press(approve=False, at=LATER)
    await wait_until(lambda: desk.events() == ["denied"])
    desk.call("c2")
    await asyncio.sleep(0.05)
    may_send.set()
    assert "refused it with the key" in (await desk.result("c2"))[0]["error"]
    assert len(desk.card.requests) == 1


async def test_an_old_result_is_not_given_to_a_new_call(tmp_path: Path) -> None:
    """What it was about may have changed since, and it would no longer count as untrusted."""
    desk, may_send = make(tmp_path), asyncio.Event()
    desk.hold = may_send
    desk.call("c1")
    await desk.shown()
    desk.gate.press(approve=True, at=LATER)
    await wait_until(lambda: desk.events() == ["approved", "done"])
    desk.call("c2")
    await asyncio.sleep(0.05)
    may_send.set()
    assert await desk.result("c2") == (RUNNING, False)
    assert len(desk.card.requests) == 1


async def test_what_is_shown_and_what_is_checked_come_from_one_look(
    tmp_path: Path, file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An editor that saves between two looks could show one version and have another changed."""
    desk, looks = with_edits(tmp_path), list[bytes]()
    real = Path.read_bytes

    def read_bytes(self: Path) -> bytes:
        read = real(self)
        if self == file:
            looks.append(read)
        return read

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    desk.call("c1", "edit_file", **CHANGE)
    await desk.shown()
    assert len(looks) == 1


async def test_a_call_the_server_took_back_is_asked_for_again(tmp_path: Path) -> None:
    desk, cleaned_up = make(tmp_path), asyncio.Event()

    async def run(_: object) -> ToolResult:
        try:
            await asyncio.sleep(60)
        finally:
            await cleaned_up.wait()  # ending what it started takes a moment
        raise AssertionError

    desk.act.run = run  # type: ignore[method-assign, assignment]
    desk.call("c1")
    await desk.shown()
    desk.gate.press(approve=True, at=LATER)
    await wait_until(lambda: desk.events() == ["approved"])
    await asyncio.sleep(0.02)
    desk.dispatcher.withdraw(["c1"])
    desk.call("c2")
    await desk.shown(2)
    cleaned_up.set()
    desk.gate.press(approve=False, at=LATER)
    assert "refused it" in (await desk.result("c2"))[0]["error"]
