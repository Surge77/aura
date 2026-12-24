"""Real processes: nothing that was started may be left behind."""

# pyright: reportPrivateUsage=false

from __future__ import annotations

import asyncio
import ctypes
import os
import sys
import time
from pathlib import Path

import pytest

from jarvis.platform import processes
from jarvis.platform.processes import run

# Starts a child at once, which writes down its number, then waits for a file, or for longer.
PARENT = """
import subprocess, sys, time, pathlib
subprocess.Popen([sys.executable, "-c", '''
import os, pathlib, time
pathlib.Path("new").write_text(str(os.getpid())); os.replace("new", "child"); time.sleep(120)
'''])
print("started", flush=True)
while not pathlib.Path(sys.argv[1]).exists(): time.sleep(0.01)
"""
SYNCHRONIZE = 0x0010_0000


async def _handle_of_the_child(folder: Path) -> int:
    """Taken while it lives, so that it cannot be mistaken for a later process."""
    async with asyncio.timeout(20):
        while not (folder / "child").exists():  # noqa: ASYNC110 - another process makes it
            await asyncio.sleep(0.02)
    handle = processes._kernel32.OpenProcess(
        SYNCHRONIZE, False, int((folder / "child").read_text())
    )
    assert handle
    assert not _has_ended(handle, 0)
    return handle


def _has_ended(handle: int, wait_ms: int) -> bool:
    return ctypes.WinDLL("kernel32").WaitForSingleObject(ctypes.c_void_p(handle), wait_ms) == 0


async def test_a_child_left_behind_ends_with_its_parent(tmp_path: Path) -> None:
    started = time.monotonic()
    command = [sys.executable, "-c", PARENT, "go"]
    task = asyncio.create_task(run(command, tmp_path, os.environ))
    child = await _handle_of_the_child(tmp_path)
    (tmp_path / "go").touch()
    done = await asyncio.wait_for(task, 20)
    assert (done.code, done.output.strip()) == (0, "started")
    assert time.monotonic() - started < 40
    assert _has_ended(child, 5_000)


async def test_cancelling_ends_everything(tmp_path: Path) -> None:
    task = asyncio.create_task(run([sys.executable, "-c", PARENT, "go"], tmp_path, os.environ))
    child = await _handle_of_the_child(tmp_path)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert _has_ended(child, 5_000)


@pytest.mark.parametrize(
    "function", ["CreateJobObjectW", "SetInformationJobObject", "AssignProcessToJobObject"]
)
async def test_nothing_runs_that_could_not_be_ended(
    function: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fails(*_: object) -> int:
        time.sleep(1)  # enough for the program to do its work, if it were running
        return 0

    monkeypatch.setattr(processes._kernel32, function, fails)
    with pytest.raises(OSError):
        await run([sys.executable, "-c", "open('ran', 'w')"], tmp_path, os.environ)
    assert not (tmp_path / "ran").exists()


async def test_endless_output_is_cut_in_the_middle(tmp_path: Path) -> None:
    code = "print('first'); print('x' * 3_000_000); print('last'); raise SystemExit(3)"
    done = await run([sys.executable, "-c", code], tmp_path, os.environ)
    assert done.code == 3
    assert done.output.startswith("first")
    assert done.output.strip().endswith("last")
    assert "left out" in done.output
    assert len(done.output) < 900_000
