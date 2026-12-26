"""Tasks in the user's own Chrome, only without limits (ADR-0052)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from typing import Any

from jarvis.browser.errand import Errand, Errands
from jarvis.redact import redact
from jarvis.tools.base import Capability, ToolError, ToolResult
from jarvis.tools.repeat import Repeat

PATIENCE_S = 25.0  # then the conversation goes on without it
MAX_TASK_CHARS = 2_000
_PASSED_ON = "Passed on to the browser, which is still at work. Say so in a few words."
_AT_WORK = "The browser is at work. Say so in a few words: the user is told when it is done."


class UseBrowser:
    name = "use_browser"
    description = (
        "Do a task on websites in the user's own Chrome, where they are logged in: find, read, "
        "compare, fill in forms, send, post, play, order. It works alone in its own tab, step by "
        "step, until it is done. Use it for anything that takes more than opening a page, instead "
        "of clicking yourself. It remembers its last task, so it can go on from there, and hears "
        "what the user adds or changes while it is at work: call it again with that."
    )
    capability = Capability.SYSTEM
    timeout_s = PATIENCE_S + 15
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "task": {
                "type": "string",
                "description": "All it needs to know: it has not heard this conversation. What the "
                "user wants, with every name, date and limit they said, and nothing they did not",
            }
        },
        "required": ["task"],
    }

    def __init__(
        self,
        errands: Errands,
        announce: Callable[[str], None],
        tell: Callable[[str, str], None],  # and rings: a title and a text
        *,
        patience_s: float = PATIENCE_S,
    ) -> None:
        self._errands = errands
        self._announce = announce
        self._tell = tell
        self._patience_s = patience_s
        self._repeat = Repeat()

    def preview(self, args: Mapping[str, Any]) -> str:
        return f"Do this in Chrome:\n{_task(args)}"

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        task = _task(args)
        last = self._errands.last
        if self._repeat.is_one(task) and last is not None:
            if self._errands.busy:
                return ToolResult(_AT_WORK, untrusted=False)
            if not last.failed:  # one that failed may be tried again
                return ToolResult(_outcome(last))
        self._repeat.done(task)
        if self._errands.busy:
            self._errands.add(task)
            self._announce(f"Also in the browser: {task}")
            return ToolResult(_PASSED_ON, untrusted=False)
        self._announce(f"In the browser: {task}")
        work = self._errands.start(task)
        try:
            await asyncio.wait([work], timeout=self._patience_s)
        except asyncio.CancelledError:  # the user talked on; the work goes on, too
            work.add_done_callback(self._late)
            raise
        if work.cancelled():
            return ToolResult("It was stopped before it began.", untrusted=False)
        if work.done():
            errand = work.result()
            self._announce(f"Browser: {errand.answer}")
            return ToolResult(_outcome(errand), error=errand.failed)
        work.add_done_callback(self._late)
        return ToolResult(_AT_WORK, untrusted=False)

    def _late(self, work: asyncio.Task[Errand]) -> None:
        if not work.cancelled():
            errand = work.result()
            title = "The browser task did not work" if errand.failed else "The browser task is done"
            self._tell(title, errand.answer)


class BrowserTask:
    name = "browser_task"
    description = (
        "What the browser task is doing, or how the last one ended. With stop, ends it: when the "
        "user says stop or cancel while it is at work."
    )
    capability = Capability.CONTROL
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "stop": {"type": "boolean", "description": "Only if the user wants it stopped"}
        },
    }

    def __init__(self, errands: Errands) -> None:
        self._errands = errands

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        errand = self._errands.last
        if errand is None:
            return ToolResult("There was no task for the browser yet.", untrusted=False)
        if args.get("stop") is True and await self._errands.stop():
            unsure = f"\nThis may have been done or not: {errand.trying}" if errand.trying else ""
            return ToolResult(f"Stopped. What it had done: {_steps(errand)}{unsure}")
        if self._errands.busy:
            return ToolResult(f"At work on: {errand.task}\nSo far: {_steps(errand)}")
        return ToolResult(f"The last task: {errand.task}\n{_outcome(errand)}")


def _task(args: Mapping[str, Any]) -> str:
    task = args.get("task")
    if not isinstance(task, str) or not task.strip():
        raise ToolError("'task' must say what to do in the browser")
    if len(task) > MAX_TASK_CHARS:
        raise ToolError(f"Say the task in at most {MAX_TASK_CHARS} characters.")
    return task.strip()


def _outcome(errand: Errand) -> str:
    how = "It did not work" if errand.failed else "Done"
    return redact(f"{how}: {errand.answer}\nIts last steps: {_steps(errand)}").text


def _steps(errand: Errand) -> str:
    return "; ".join(errand.steps[-6:]) or "nothing yet"
