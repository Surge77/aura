"""Real processes: nothing that was started may be left behind."""

from __future__ import annotations

import asyncio
import os
import sys
import time
from pathlib import Path

import pytest

from aura.platform.processes import run

# Starts a child that writes to a file for as long as it lives, then waits, or not.
PARENT = """
import subprocess, sys, time
subprocess.Popen([sys.executable, "-c", '''
import time
while True:
    open("alive", "a").write("x"); time.sleep(0.02)
'''])
while not __import__("os").path.exists("alive"): time.sleep(0.01)
print("started", flush=True)
time.sleep(float(sys.argv[1]))
"""


async def _grows(file: Path) -> bool:
    await asyncio.sleep(0.2)
    before = file.stat().st_size
    await asyncio.sleep(0.3)
    return file.stat().st_size > before


async def test_a_child_left_behind_ends_with_its_parent(tmp_path: Path) -> None:
    started = time.monotonic()
    done = await asyncio.wait_for(
        run([sys.executable, "-c", PARENT, "0"], tmp_path, os.environ), 20
    )
    assert (done.code, done.output.strip()) == (0, "started")
    assert time.monotonic() - started < 15
    assert not await _grows(tmp_path / "alive")


async def test_cancelling_ends_everything(tmp_path: Path) -> None:
    task = asyncio.create_task(run([sys.executable, "-c", PARENT, "60"], tmp_path, os.environ))
    for _ in range(500):
        if (tmp_path / "alive").exists():
            break
        await asyncio.sleep(0.02)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not await _grows(tmp_path / "alive")


async def test_endless_output_is_cut_in_the_middle(tmp_path: Path) -> None:
    code = "print('first'); print('x' * 3_000_000); print('last'); raise SystemExit(3)"
    done = await run([sys.executable, "-c", code], tmp_path, os.environ)
    assert done.code == 3
    assert done.output.startswith("first")
    assert done.output.strip().endswith("last")
    assert "left out" in done.output
    assert len(done.output) < 900_000
