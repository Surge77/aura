"""The MCP client with a real server process."""

from __future__ import annotations

import asyncio
import ctypes
import json
import sys
from collections.abc import AsyncIterator, Callable
from contextlib import AsyncExitStack
from pathlib import Path

import pytest

from jarvis.mcp import McpError, McpServer

SERVER = Path(__file__).parent / "mcp_server.py"
Start = Callable[..., McpServer]
SYNCHRONIZE = 0x0010_0000


@pytest.fixture
async def start(tmp_path: Path) -> AsyncIterator[Start]:
    async with AsyncExitStack() as stack:

        def make(habit: str = "", *, starts_s: float = 20, answers_s: float = 20) -> McpServer:
            command = [sys.executable, str(SERVER), habit]
            server = McpServer(command, tmp_path, starts_s=starts_s, answers_s=answers_s)
            stack.push_async_callback(server.close)
            return server

        yield make


def starts(folder: Path) -> int:
    return len((folder / "starts").read_text().splitlines())


async def test_it_starts_once_and_answers_what_was_asked(start: Start, tmp_path: Path) -> None:
    server = start()
    answers = await asyncio.gather(*(server.call("links", {"target": t}) for t in ("a", "b")))
    assert [json.loads(answer.text)["target"] for answer in answers] == ["a", "b"]
    assert not answers[0].error
    assert starts(tmp_path) == 1


async def test_it_is_not_told_the_api_key(start: Start, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "very-private")
    assert json.loads((await start().call("links", {})).text)["key"] == "no key here"


async def test_a_call_that_was_given_up_does_not_answer_the_next_one(start: Start) -> None:
    server = start()
    await server.call("links", {})
    given_up = asyncio.create_task(server.call("links", {"target": "slow"}))
    await asyncio.sleep(0.1)
    given_up.cancel()
    answer = await server.call("links", {"target": "next"})
    assert json.loads(answer.text)["target"] == "next"


async def test_giving_up_during_the_start_does_not_start_it_again(
    start: Start, tmp_path: Path
) -> None:
    server = start("slow to start")
    given_up = asyncio.create_task(server.call("links", {}))
    async with asyncio.timeout(20):
        while not (tmp_path / "starts").exists():  # noqa: ASYNC110 - another process makes it
            await asyncio.sleep(0.01)
    given_up.cancel()
    await server.call("links", {})
    assert starts(tmp_path) == 1


@pytest.mark.parametrize("target", ["stop", "nonsense"])
async def test_after_a_failure_it_starts_again(start: Start, tmp_path: Path, target: str) -> None:
    server = start()
    with pytest.raises(McpError):
        await server.call("links", {"target": target})
    assert not (await server.call("links", {})).error
    assert starts(tmp_path) == 2


async def test_no_answer_in_time(start: Start, tmp_path: Path) -> None:
    server = start(answers_s=0.3)
    with pytest.raises(McpError, match="no answer in time"):
        await server.call("links", {"target": "never"})
    await server.call("links", {})
    assert starts(tmp_path) == 2


async def test_a_server_that_does_not_start(start: Start, tmp_path: Path) -> None:
    with pytest.raises(McpError, match="has stopped"):
        await start("stops").call("links", {})
    missing = McpServer([str(tmp_path / "missing.exe")], tmp_path)
    with pytest.raises(McpError):
        await missing.call("links", {})
    with pytest.raises(McpError, match="no answer in time"):
        await start("slow to start", starts_s=0.2).call("links", {})


async def test_close_ends_it(start: Start, tmp_path: Path) -> None:
    server = start()
    await server.call("links", {})
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.OpenProcess.restype = ctypes.c_void_p
    process = ctypes.c_void_p(
        kernel32.OpenProcess(SYNCHRONIZE, False, int((tmp_path / "starts").read_text()))
    )
    assert process
    assert kernel32.WaitForSingleObject(process, 0) != 0
    await server.close()
    assert kernel32.WaitForSingleObject(process, 5_000) == 0
    kernel32.CloseHandle(process)
    await server.close()  # twice does no harm
