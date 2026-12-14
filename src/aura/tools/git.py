"""READ tool: `git status` of the project, as structured text.

Runs a fixed argument list (no shell, nothing from the model reaches the command line) with a
timeout, in the project root only.
"""

from __future__ import annotations

import asyncio
import shutil
from collections.abc import Mapping
from pathlib import PurePosixPath
from typing import Any

from aura.policy import Policy, is_sensitive
from aura.tools.base import Capability, ToolResult

TIMEOUT_S = 10.0
_ARGS = ("status", "--porcelain=v1", "--branch", "--untracked-files=normal")


def summarize(porcelain: str) -> str:
    """Turn `git status --porcelain=v1 --branch` into short lines; hide sensitive paths."""
    branch = "unknown"
    groups: dict[str, list[str]] = {"modified": [], "staged": [], "untracked": [], "other": []}
    for line in porcelain.splitlines():
        if line.startswith("## "):
            branch = line[3:].split("...")[0].removeprefix("No commits yet on ")
            continue
        code, path = line[:2], line[3:].split(" -> ")[-1].strip('"')
        if is_sensitive(PurePosixPath(path)):
            continue
        if code == "??":
            groups["untracked"].append(path)
        elif code[0] not in " ?":
            groups["staged"].append(path)
        elif code[1] == "M":
            groups["modified"].append(path)
        else:
            groups["other"].append(f"{code.strip()} {path}")
    out = [f"branch: {branch}"]
    out += [f"{name}: {', '.join(paths)}" for name, paths in groups.items() if paths]
    if len(out) == 1:
        out.append("working tree clean")
    return "\n".join(out)


class GitStatus:
    name = "git_status"
    description = "The git branch and changed files of the current project."
    capability = Capability.READ
    parameters: Mapping[str, Any] = {"type": "object", "properties": {}}

    def __init__(self, policy: Policy) -> None:
        self._policy = policy

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        git = shutil.which("git")
        if git is None:
            return ToolResult("git is not installed", untrusted=False, error=True)
        proc = await asyncio.create_subprocess_exec(
            git,
            *_ARGS,
            cwd=self._policy.project_root,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            out, err = await asyncio.wait_for(proc.communicate(), TIMEOUT_S)
        except TimeoutError:
            proc.kill()
            await proc.wait()
            return ToolResult("git status timed out", untrusted=False, error=True)
        if proc.returncode != 0:
            message = err.decode(errors="replace").strip()
            return ToolResult(f"git status failed: {message}", untrusted=False, error=True)
        return ToolResult(summarize(out.decode(errors="replace")))
