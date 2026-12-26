"""Handing a big coding task to Claude Code, and hearing how it went (ADR-0044).

It changes files and runs the project's tests on its own, so the user decides with their key, for
the task as it is handed over. Only there if Claude Code is installed.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from jarvis.claude_code import ClaudeCode, ClaudeError
from jarvis.policy import Policy
from jarvis.redact import redact
from jarvis.tools.base import Capability, ToolError, ToolResult
from jarvis.tools.repeat import Repeat

MAX_TASK_CHARS = 4_000
_MAX_SAID = 3_000
_STARTED = (
    "Claude Code has started. Say that it takes some minutes, and that they will be told when it "
    "is done."
)


class AskClaudeCode:
    name = "ask_claude_code"
    description = (
        "Hand a coding task in the current project to Claude Code, a coding agent on this PC: when "
        "the user asks for Claude, or for work on many files, like a new feature. Not for one "
        "small fix or a question. If the user asks for Claude in the browser, it can do that too. "
        "It takes minutes and works alone; the user is told when it is done, so do not wait for it."
    )
    capability = Capability.EXECUTE
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "task": {
                "type": "string",
                "description": "All it needs to know: it has not heard this conversation. What the "
                "user wants, in their words, and nothing they did not say",
            },
            "follow_up": {
                "type": "boolean",
                "description": "True if it is about what Claude Code did last",
            },
        },
        "required": ["task"],
    }

    def __init__(self, policy: Policy, claude: ClaudeCode, announce: Callable[[str], None]) -> None:
        self._policy = policy
        self._claude = claude
        self._announce = announce
        self._repeat = Repeat()

    def preview(self, args: Mapping[str, Any]) -> str:
        task, follow_up = _asked(args)
        more = ", going on with its last task" if follow_up else ""
        return (
            f"Hand this to Claude Code{more}. It changes files and runs tests by itself, and uses "
            f"your Claude plan:\n{task}\nin {self._root()}"
        )

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        task, follow_up = _asked(args)
        if self._repeat.is_one(task):
            return ToolResult(_STARTED, untrusted=False)
        try:
            self._claude.start(task, self._root(), follow_up=follow_up)
        except ClaudeError as exc:
            raise ToolError(str(exc)) from exc
        self._repeat.done(task)
        self._announce(f"Claude Code is working on: {task}")
        return ToolResult(_STARTED, untrusted=False)

    def _root(self) -> Path:
        return self._policy.project_root.resolve()


class ClaudeCodeStatus:
    name = "claude_code_status"
    description = "What Claude Code is doing, or what it did last. With stop, ends its work."
    capability = Capability.CONTROL
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "stop": {"type": "boolean", "description": "Only if the user wants it stopped"}
        },
    }

    def __init__(self, claude: ClaudeCode, announce: Callable[[str], None]) -> None:
        self._claude = claude
        self._announce = announce

    def preview(self, args: Mapping[str, Any]) -> str:
        return "Stop Claude Code" if args.get("stop") is True else "Look at what Claude Code does"

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        if args.get("stop") is True and await self._claude.stop() is not None:
            self._announce("Claude Code was stopped.")
            done = "Stopped. What it had changed until then stays changed: say so."
            return ToolResult(done, untrusted=False)
        job = self._claude.job
        if job is None:
            return ToolResult("Claude Code has been given nothing to do yet.", untrusted=False)
        minutes, task = self._claude.minutes(job), redact(job.task).text[:300]
        if self._claude.busy:
            now = f"At work for {minutes} minutes on: {task}\nAt the moment: {job.step}"
            return ToolResult(redact(now).text)
        how = "It did not finish" if job.failed else f"Done after {minutes} minutes"
        refused = "; ".join(job.refused[:5])
        lines = [f"Its last task: {task}", f"{how}. It says: {_short(job.said)}"]
        lines += [f"It was not allowed to do this: {refused}"] if refused else []
        return ToolResult(redact("\n".join(lines)).text)


def _asked(args: Mapping[str, Any]) -> tuple[str, bool]:
    task = args.get("task")
    if not isinstance(task, str) or not task.strip():
        raise ToolError("'task' must say what Claude Code should do")
    if len(task) > MAX_TASK_CHARS:
        raise ToolError(f"Say the task in at most {MAX_TASK_CHARS} characters.")
    return task.strip(), args.get("follow_up") is True


def _short(text: str) -> str:
    """The end counts most: that is where it says what is left to do."""
    text = redact(text).text
    return text if len(text) <= _MAX_SAID else f"...{text[-_MAX_SAID:]}"
