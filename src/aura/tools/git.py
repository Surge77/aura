"""READ tool: `git status` of the project, as structured text.

Runs a fixed argument list (no shell, nothing from the model reaches the command line) with a
timeout, in the project root only.

`git status` is not purely a read: a repository's own config can make it run commands
(`core.fsmonitor`, clean filters for attribute-matched files, and more). `.git/config` is not
copied by `git clone`, but a project folder that arrives with its `.git` (an archive, a shared
drive) can carry one. So the tool refuses to run git when the repository-level config defines
anything git could execute, and disables fsmonitor on the command line regardless.
"""

from __future__ import annotations

import asyncio
import re
import shutil
from collections.abc import Mapping
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from aura.policy import Policy, is_sensitive
from aura.tools.base import Capability, ToolResult

TIMEOUT_S = 10.0
# Command-line config has the highest precedence, so this beats any repository setting.
_SAFETY = ("--no-optional-locks", "-c", "core.fsmonitor=false")
_STATUS = ("status", "--porcelain=v1", "--branch", "--untracked-files=normal")
# Tracked, or new and not ignored. Runs no filter: it only compares names.
_FILES = ("ls-files", "-z", "--cached", "--others", "--exclude-standard", "--deduplicate")
# -z: NUL-separated, so no character inside a key name can split an entry.
_CONFIG = ("config", "--list", "--show-scope", "--name-only", "-z")

# Config keys that can make git run a program. Only repository-level scopes are checked: the
# user's own global and system config are trusted.
RISKY_KEYS = re.compile(
    r"^(?:core\.(?:fsmonitor|hookspath|sshcommand|pager|editor|askpass|gitproxy)"
    r"|filter\..+\.(?:clean|smudge|process)"
    r"|diff\..+\.(?:textconv|command)"
    r"|merge\..+\.driver"
    r"|include\.path|includeif\..+\.path"
    r"|credential\..*helper|uploadpack\.packobjectshook|sequence\.editor|gpg\..*program)$",
    re.IGNORECASE,
)
_REPO_SCOPES = {"local", "worktree"}


def risky_repo_keys(config_listing: str) -> list[str]:
    """Keys from `git config --list --show-scope --name-only -z` that could run a program.

    The listing alternates scope and key, each terminated by NUL.
    """
    fields = config_listing.split("\0")
    found: list[str] = []
    for scope, key in zip(fields[0::2], fields[1::2], strict=False):
        if scope in _REPO_SCOPES and RISKY_KEYS.match(key):
            found.append(key)
    return found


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


async def _git(git: str, cwd: Path, *args: str) -> tuple[int, str, str]:
    proc = await asyncio.create_subprocess_exec(
        git,
        *_SAFETY,
        *args,
        cwd=cwd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(), TIMEOUT_S)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        raise
    code = proc.returncode if proc.returncode is not None else -1
    return code, out.decode(errors="replace"), err.decode(errors="replace").strip()


async def why_not_git(root: Path) -> str:
    """The reason not to let git, or a program that uses it, work in this folder. Else nothing."""
    git = shutil.which("git")
    if git is None:
        return ""
    try:
        code, listing, _ = await _git(git, root, *_CONFIG)
    except TimeoutError:
        return "git timed out"
    if code == 0 and (risky := risky_repo_keys(listing)):
        return (
            "This repository's own git config can run programs "
            f"({', '.join(sorted(set(risky)))}), so AURA will not run git here."
        )
    return ""


async def listed_files(folder: Path) -> list[str] | None:
    """The project's own files in this folder, as git sees it. None if it cannot tell: no
    repository, one that git must not work in, or a folder that it ignores."""
    git = shutil.which("git")
    if git is None or await why_not_git(folder):
        return None
    try:
        code, out, _ = await _git(git, folder, *_FILES)
    except TimeoutError:
        return None
    # A repository made by somebody else can name any path: only those in the folder count.
    names = [PureWindowsPath(name) for name in out.split("\0") if name]
    own = [name.as_posix() for name in names if not name.anchor and ".." not in name.parts]
    return own if code == 0 and own else None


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
        root = self._policy.project_root
        if why := await why_not_git(root):
            return ToolResult(why, untrusted=False, error=True)
        try:
            code, out, err = await _git(git, root, *_STATUS)
        except TimeoutError:
            return ToolResult("git timed out", untrusted=False, error=True)
        if code != 0:
            return ToolResult(f"git status failed: {err}", untrusted=False, error=True)
        return ToolResult(summarize(out))
