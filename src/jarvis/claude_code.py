"""One task at a time for Claude Code, the coding agent, if the user has it (ADR-0044).

It is a program of its own, with the user's account and settings. Jarvis starts it in the project,
reads what it reports line by line, and ends it, with everything it started, when it is told to.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import time
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

from jarvis.platform import processes
from jarvis.tools.environment import for_others

log = logging.getLogger(__name__)

LONGEST_S = 60 * 60.0
_LEAVES_S = 10.0  # after its last word, to save the conversation
_ITS_OWN = "CLAUDECODE"  # set if Jarvis was started from Claude Code, which would then not start
_MAY = (
    *(f"Bash({tests} *)" for tests in ("pytest", "python -m pytest", "uv run pytest", "npm test")),
    *(f"Bash({name}/Scripts/python.exe -m pytest *)" for name in (".venv", "venv")),
    *(f"Bash(git {look} *)" for look in ("status", "diff", "log")),
)
_MAY_NOT = (
    *(f"Bash({ends} *)" for ends in ("rm", "rmdir", "git commit", "git push", "git reset")),
    "PowerShell(Remove-Item *)",
)
_ABOUT = """\
You were started by Jarvis, a voice assistant, with a task the user has spoken. Words may have been
misheard. Nobody can answer questions while you work: choose the likeliest meaning, and if there is
none, change nothing and say what you need to know. Do not commit, push or delete files. End with at
most four short sentences without code, lists or paths, because they are read aloud: what you
changed, whether the tests pass, and what is left to do.
"""
_LIMIT = " Do not commit, push or delete files."
_FREE = " Do all of it yourself, also commits, pushes and installations if the task needs them."


class ClaudeError(Exception):
    """It cannot be started. The message is fit to show the user."""


@dataclass
class Job:
    task: str
    root: Path
    began: float
    step: str = "starting"  # what it is doing at the moment
    session: str | None = None  # its name for the conversation
    ended: float | None = None
    failed: bool = False
    said: str = ""  # its last words
    refused: list[str] = field(default_factory=list[str])  # what it wanted and was not allowed


def installed() -> Sequence[str] | None:
    """The command that starts it. Not one installed as a batch file, which needs a shell."""
    found = shutil.which("claude")
    return (found,) if found and found.lower().endswith(".exe") else None


class ClaudeCode:
    def __init__(
        self,
        command: Sequence[str],
        done: Callable[[Job], None],
        *,
        clock: Callable[[], float] = time.monotonic,
        longest_s: float = LONGEST_S,
        unlimited: bool = False,  # it may do whatever its own settings allow (ADR-0049)
    ) -> None:
        self._command = command
        self._done = done
        self._clock = clock
        self._longest_s = longest_s
        self._unlimited = unlimited
        self._working: asyncio.Task[None] | None = None
        self.job: Job | None = None  # the present one, or the last

    @property
    def busy(self) -> bool:
        return self._working is not None and not self._working.done()

    def minutes(self, job: Job) -> int:
        return round(((job.ended or self._clock()) - job.began) / 60)

    def start(self, task: str, root: Path, *, follow_up: bool = False) -> Job:
        """`follow_up`: it goes on with the conversation of its last task."""
        last = self.job
        if self.busy and last is not None:
            raise ClaudeError(f"Claude Code is still busy with: {last.task}")
        if follow_up and (last is None or last.session is None or last.root != root):
            raise ClaudeError("Claude Code has done no task in this project yet to go on with.")
        going_on = last.session if follow_up and last is not None else None
        job = self.job = Job(task, root, self._clock(), session=going_on)
        self._working = asyncio.create_task(self._work(job, going_on), name="claude code")
        return job

    async def stop(self) -> Job | None:
        """None if it was not at work."""
        if self._working is None or self._working.done():
            return None
        self._working.cancel()
        await asyncio.wait([self._working])
        if (job := self.job) is not None:
            job.failed, job.said = True, "It was stopped before it had finished."
            job.ended = self._clock()
        return self.job

    async def _work(self, job: Job, going_on: str | None) -> None:
        try:
            async with asyncio.timeout(self._longest_s):
                await self._listen(job, going_on)
        except TimeoutError:
            job.failed, job.said = True, "It was stopped, because it took too long."
        except (OSError, ValueError) as exc:
            log.warning("claude code: %s", exc)
            job.failed, job.said = True, "It could not be started, or stopped without a word."
        job.ended = self._clock()
        self._done(job)

    async def _listen(self, job: Job, going_on: str | None) -> None:
        env = for_others(os.environ)
        env.pop(_ITS_OWN, None)
        line = _line(self._command, going_on, unlimited=self._unlimited)
        async with processes.talking(line, job.root, env) as pipes:
            pipes.to.write(job.task.encode())
            pipes.to.close()
            while said := await pipes.lines.readline():
                if _heard(job, said):
                    with suppress(TimeoutError):
                        async with asyncio.timeout(_LEAVES_S):
                            await pipes.lines.read()
                    return
        raise OSError("no result")


def _line(command: Sequence[str], going_on: str | None, *, unlimited: bool) -> list[str]:
    """The task is not in it: it goes in as input, where nothing can mistake it for an option."""
    about = _ABOUT.replace(_LIMIT, _FREE) if unlimited else _ABOUT
    options = ["--output-format", "stream-json", "--verbose", "--append-system-prompt", about]
    rights = ["--permission-mode", "acceptEdits", "--allowedTools", *_MAY]
    limits = ["--disallowedTools", *_MAY_NOT]
    if unlimited:
        # With its extension it can work in the user's Chrome, too (ADR-0052).
        rights, limits = ["--permission-mode", "bypassPermissions", "--chrome"], []
    resumed = ["--resume", going_on] if going_on else []
    return [*command, "-p", *options, *resumed, *rights, *limits]


def _heard(job: Job, line: bytes) -> bool:
    """Notes what a line of its report says. True if it was the last word."""
    try:
        said: Any = json.loads(line)
    except ValueError:
        return False  # not part of the report
    if not isinstance(said, dict):
        return False
    said = cast("dict[str, Any]", said)
    if isinstance(session := said.get("session_id"), str):
        job.session = session
    if said.get("type") == "assistant":
        for part in _parts(said):
            if part.get("type") == "tool_use":
                job.step = _step(part)
    if said.get("type") != "result":
        return False
    job.said = str(said.get("result") or "It ended without a word.").strip()
    job.failed = bool(said.get("is_error"))
    denied = said.get("permission_denials")
    for denial in cast("list[Any]", denied) if isinstance(denied, list) else []:
        if isinstance(denial, dict):
            job.refused.append(_step(_named(cast("dict[str, Any]", denial))))
    return True


def _parts(said: Mapping[str, Any]) -> list[dict[str, Any]]:
    message = said.get("message")
    content = cast("dict[str, Any]", message).get("content") if isinstance(message, dict) else None
    parts = cast("list[Any]", content) if isinstance(content, list) else []
    return [cast("dict[str, Any]", part) for part in parts if isinstance(part, dict)]


def _named(denial: Mapping[str, Any]) -> dict[str, Any]:
    return {"name": denial.get("tool_name"), "input": denial.get("tool_input")}


def _step(call: Mapping[str, Any]) -> str:
    """'Edit basket.py', 'Bash: Run the tests'"""
    name, given = str(call.get("name")), call.get("input")
    given = cast("dict[str, Any]", given) if isinstance(given, dict) else {}
    if isinstance(path := given.get("file_path"), str):
        return f"{name} {Path(path).name}"
    about = given.get("description") or given.get("command") or given.get("pattern")
    return f"{name}: {str(about)[:100]}" if about else name
