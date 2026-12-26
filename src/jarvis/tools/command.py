"""Any PowerShell command, for a user who has taken the limits off (ADR-0049).

A command that takes long goes on by itself: the conversation does not wait for an installation.
What a command starts, such as a program with a window, stays when the command is over; if it is
stopped, all of it ends.
"""

from __future__ import annotations

import asyncio
import os
import shutil
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from jarvis.platform import processes
from jarvis.policy import Policy
from jarvis.redact import redact
from jarvis.tools.base import Capability, ToolError, ToolResult
from jarvis.tools.environment import for_others
from jarvis.tools.never import refusal
from jarvis.tools.repeat import Repeat
from jarvis.tools.shorten import shortened

PATIENCE_S = 20.0  # then the conversation goes on without it
LONGEST_S = 60 * 60.0
MAX_CHARS = 8_000
_RESULT, _STOP = "result", "stop"
_BEFORE = """\
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$ProgressPreference = 'SilentlyContinue'
"""


class RunCommand:
    name = "run_command"
    description = (
        "Run a PowerShell command on the user's PC. For everything that no other tool does: "
        "settings, files and folders anywhere, programs and processes, installing with winget, "
        "the clipboard, the network, git. Nobody can answer a question it asks: give it the "
        "options that say yes. One that takes long goes on by itself."
    )
    capability = Capability.SYSTEM
    timeout_s = PATIENCE_S + 10
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "command": {"type": "string"},
            "folder": {"type": "string", "description": "Where. Default: the project"},
            "running": {
                "type": "string",
                "enum": [_RESULT, _STOP],
                "description": "Instead of command, about the last one that took long: what came "
                "of it, or stop it",
            },
        },
    }

    def __init__(
        self,
        policy: Policy,
        done: Callable[[str, str], None],
        *,
        patience_s: float = PATIENCE_S,
        longest_s: float = LONGEST_S,
    ) -> None:
        self._policy = policy
        self._done = done  # tells the user what became of a long one: a title and a text
        self._patience_s = patience_s
        self._longest_s = longest_s
        self._repeat = Repeat()
        self._running: dict[asyncio.Task[ToolResult], str] = {}
        self._long: asyncio.Task[ToolResult] | None = None  # the last one nobody waited for

    def preview(self, args: Mapping[str, Any]) -> str:
        if args.get("running") is not None:
            return f"The command that is still running: {args['running']}"
        return f"Run in PowerShell:\n{_command(args)}\nin {self._folder(args)}"

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        if (about := args.get("running")) is not None:
            return await self._about_the_long_one(about)
        command, folder = _command(args), self._folder(args)
        if why := refusal(command):
            raise ToolError(why)
        if self._repeat.is_one(f"{folder} {command}"):
            return ToolResult("That was run a moment ago. Do not repeat it.", untrusted=False)
        self._repeat.done(f"{folder} {command}")
        task = asyncio.create_task(self._work(command, folder), name="command")
        self._running[task] = command
        task.add_done_callback(self._over)
        await asyncio.wait([task], timeout=self._patience_s)
        if task.done():
            self._repeat.done(f"{folder} {command}")  # it may have taken longer than a moment
            return task.result()
        self._long = task
        return ToolResult(
            "It is still running. Say so: the user is told when it is done.", untrusted=False
        )

    async def aclose(self) -> list[str]:
        """Those that had not finished. They are stopped."""
        cut_short = [*self._running.values()]
        for task in [*self._running]:
            task.cancel()
        await asyncio.gather(*self._running, return_exceptions=True)
        return cut_short

    async def _work(self, command: str, folder: Path) -> ToolResult:
        try:
            async with asyncio.timeout(self._longest_s):
                done = await processes.run(
                    [*_powershell(), _BEFORE + command],
                    folder,
                    for_others(os.environ),
                    leave_children=True,
                )
        except TimeoutError:
            return ToolResult("It took too long and was stopped.", untrusted=False, error=True)
        except OSError as exc:
            said = f"PowerShell could not be started: {exc.strerror}."
            return ToolResult(said, untrusted=False, error=True)
        output = shortened(done.output.replace("\r\n", "\n")) or "(no output)"
        if done.code == 0:
            return ToolResult(f"Done.\n{output}")
        return ToolResult(f"It failed (exit code {done.code}).\n{output}", error=True)

    def _over(self, task: asyncio.Task[ToolResult]) -> None:
        command = self._running.pop(task)
        if task is not self._long or task.cancelled():
            return
        title = "A command failed" if task.result().error else "A command is done"
        self._done(title, redact(command).text[:200])

    async def _about_the_long_one(self, about: object) -> ToolResult:
        if about not in (_RESULT, _STOP):
            raise ToolError(f"'running' must be {_RESULT} or {_STOP}")
        if self._long is None:
            raise ToolError("No command has taken long.")
        if about == _STOP and not self._long.done():
            self._long.cancel()
            await asyncio.wait([self._long])
            return ToolResult("It is stopped.", untrusted=False)
        if self._long.cancelled():
            return ToolResult("It was stopped.", untrusted=False)
        if not self._long.done():
            return ToolResult("It is still running.", untrusted=False)
        return self._long.result()

    def _folder(self, args: Mapping[str, Any]) -> Path:
        root, folder = self._policy.project_root.resolve(), args.get("folder")
        if folder is None:
            return root
        path = root / os.path.expandvars(str(folder))
        if not path.is_dir():
            raise ToolError(f"There is no folder {folder!r}.")
        return path


def _command(args: Mapping[str, Any]) -> str:
    command = args.get("command")
    if not isinstance(command, str) or not command.strip():
        raise ToolError("'command' must be a PowerShell command")
    if len(command) > MAX_CHARS:
        raise ToolError("That is too long. Do it in smaller steps.")
    return command.strip()


def _powershell() -> list[str]:
    """The newer one if the user has it: it knows && and ||."""
    system = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"
    old = system / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    program = shutil.which("pwsh") or str(old)
    return [program, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command"]
