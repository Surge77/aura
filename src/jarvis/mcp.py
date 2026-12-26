"""A small client for one MCP server on this PC: start it, call its tools, end it (ADR-0031).

Only what Jarvis needs of the protocol: JSON lines over the server's input and output. What the
server says about its tools is ignored, and what it asks of Jarvis is not answered.
"""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import Mapping, Sequence
from contextlib import AsyncExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from jarvis.platform import processes
from jarvis.platform.processes import Pipes
from jarvis.tools.environment import NO_FETCHING, for_others

VERSION = "2025-06-18"
STARTS_S = 60.0  # the first time, it may have to read the whole project
ANSWERS_S = 20.0


class McpError(Exception):
    """The server did not start, or did not answer."""


@dataclass(frozen=True)
class Answer:
    text: str
    error: bool  # the server's own "that did not work"


class McpServer:
    """Starts at the first call and stays until `close`. After a failure the next call starts it
    again."""

    def __init__(
        self,
        command: Sequence[str],
        cwd: Path,
        *,
        starts_s: float = STARTS_S,
        answers_s: float = ANSWERS_S,
        env: Mapping[str, str] | None = None,  # a secret of its own that it has to know
    ) -> None:
        self.cwd = cwd
        self._command = command
        self._starts_s = starts_s
        self._answers_s = answers_s
        self._env = dict(env or {})
        self._one_at_a_time = asyncio.Lock()
        self._life = AsyncExitStack()
        self._starting: asyncio.Task[Pipes] | None = None
        self._asked = 0

    async def call(self, tool: str, args: Mapping[str, Any]) -> Answer:
        """McpError if there is no answer. Cancelling leaves the server running, and starting."""
        async with self._one_at_a_time:
            if self._starting is None:
                self._starting = asyncio.create_task(self._start())
            starting = self._starting
            try:
                pipes = await asyncio.shield(starting)
                async with asyncio.timeout(self._answers_s):
                    return _answer(
                        await self._ask(pipes, "tools/call", {"name": tool, "arguments": args})
                    )
            except (OSError, ValueError, TimeoutError) as exc:
                await self.close()
                raise McpError(str(exc) or "no answer in time") from exc

    async def close(self) -> None:
        starting, self._starting = self._starting, None
        if starting is not None:
            starting.cancel()
            await asyncio.wait([starting])
            if not starting.cancelled():
                starting.exception()  # seen: it was told, or nobody asks any more
        life, self._life = self._life, AsyncExitStack()
        await life.aclose()

    async def _start(self) -> Pipes:
        async with asyncio.timeout(self._starts_s):
            env = for_others(os.environ) | NO_FETCHING | self._env
            pipes = await self._life.enter_async_context(
                processes.talking(self._command, self.cwd, env)
            )
            me = {"name": "jarvis", "version": "0"}
            hello = {"protocolVersion": VERSION, "capabilities": {}, "clientInfo": me}
            await self._ask(pipes, "initialize", hello)
            await _send(pipes, {"method": "notifications/initialized"})
        return pipes

    async def _ask(self, pipes: Pipes, method: str, params: Mapping[str, Any]) -> dict[str, Any]:
        self._asked += 1
        number = self._asked
        await _send(pipes, {"id": number, "method": method, "params": params})
        while line := await pipes.lines.readline():
            said = _object(json.loads(line))
            # Others: the answer to a call that was given up, or something the server wants.
            if said.get("id") == number and "method" not in said:
                if "result" not in said:
                    raise ValueError("it does not understand the question")
                return _object(said["result"])
        raise OSError("it has stopped")


async def _send(pipes: Pipes, message: Mapping[str, Any]) -> None:
    pipes.to.write(json.dumps({"jsonrpc": "2.0", **message}).encode() + b"\n")
    await pipes.to.drain()


def _object(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("it does not speak MCP")
    return cast("dict[str, Any]", value)


def _answer(result: Mapping[str, Any]) -> Answer:
    content = result.get("content")
    parts = cast("list[object]", content) if isinstance(content, list) else []
    texts = [str(_object(part).get("text", "")) for part in parts]
    return Answer("\n".join(text for text in texts if text), error=bool(result.get("isError")))
