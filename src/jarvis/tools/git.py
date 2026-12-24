"""READ tool: `git status` of the project, as structured text.

Runs a fixed argument list (no shell, nothing from the model reaches the command line) with a
timeout, in the project root only.

`git status` is not purely a read: a repository's own config can make it run commands
(`core.fsmonitor`, clean filters for attribute-matched files, and more). `.git/config` is not
copied by `git clone`, but a project folder that arrives with its `.git` (an archive, a shared
drive) can carry one. So the tool refuses to run git when the repository-level config defines
anything git could execute, and disables fsmonitor on the command line regardless.

Two more ways out are closed. Git fetches an object that a "partial" repository lacks, with a
program the config names: it may not fetch at all. And a repository can point at another
computer, where Windows would log in: that is looked for before git starts.
"""

from __future__ import annotations

import asyncio
import os
import re
import shutil
from collections.abc import Mapping
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from jarvis.policy import Policy, is_sensitive, leaves
from jarvis.tools.base import Capability, ToolResult
from jarvis.tools.environment import NO_FETCHING

TIMEOUT_S = 10.0
# Command-line config has the highest precedence, so this beats any repository setting.
_SAFETY = ("--no-optional-locks", "-c", "core.fsmonitor=false")
_STATUS = ("status", "--porcelain=v1", "--branch", "--untracked-files=normal")
# Tracked, or new and not ignored. Runs no filter: it only compares names.
_FILES = ("ls-files", "-z", "--cached", "--others", "--exclude-standard", "--deduplicate")
# -z: NUL-separated, so no character inside a key name can split an entry.
_CONFIG = ("config", "--list", "--show-scope", "-z")
_TOP = ("rev-parse", "--show-toplevel")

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
_POINTERS = (".git", ".git/commondir", ".git/objects/info/alternates")  # files that name folders
_NETWORK = re.compile(r"^(?:gitdir:)?\s*[\\/]{2}", re.MULTILINE)


def _repo_config(listing: str) -> list[tuple[str, str]]:
    """Keys and values the repository itself sets, from `git config --list --show-scope -z`.

    The listing alternates scope and entry, each terminated by NUL; an entry is key, line feed,
    value.
    """
    fields = listing.split("\0")
    pairs = zip(fields[0::2], fields[1::2], strict=False)
    entries = [entry.partition("\n") for scope, entry in pairs if scope in _REPO_SCOPES]
    return [(key, value) for key, _, value in entries]


def risky_repo_keys(config_listing: str) -> list[str]:
    """Those that could run a program, or make git look at another computer. An address to fetch
    from is fine: git may not fetch."""
    return [
        key
        for key, value in _repo_config(config_listing)
        if RISKY_KEYS.match(key) or (_NETWORK.match(value) and not key.lower().endswith("url"))
    ]


def _points_away(root: Path) -> bool:
    """Whether the repository of this folder says that parts of it are on another computer."""
    folder = root.resolve()
    for above in (folder, *folder.parents):
        if leaves(above / ".git", folder.drive.lower()):
            return True
        if (above / ".git").exists():
            named = [above / pointer for pointer in _POINTERS]
            texts = [p.read_text("utf-8", "replace") for p in named if p.is_file()]
            return any(_NETWORK.search(text) for text in texts)
    return False


def _contains(top: str, root: Path) -> bool:
    return bool(top) and root.resolve().is_relative_to(top)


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
        env={**os.environ, **NO_FETCHING},
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(), TIMEOUT_S)
    except (TimeoutError, asyncio.CancelledError):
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
        if _points_away(root):
            return (
                "This repository lies partly on another computer, so Jarvis will not run git here."
            )
        code, listing, _ = await _git(git, root, *_CONFIG)
        if code != 0:
            return ""  # no repository
        if risky := risky_repo_keys(listing):
            return (
                "This repository's own git config can run programs or look elsewhere "
                f"({', '.join(sorted(set(risky)))}), so Jarvis will not run git here."
            )
        if "core.worktree" in (key.lower() for key, _ in _repo_config(listing)):
            _, top, _ = await _git(git, root, *_TOP)  # a submodule says so too, rightly
            if not _contains(top.strip(), root):
                return "This repository is about another folder, so Jarvis will not run git here."
    except TimeoutError:
        return "git timed out"
    except OSError as exc:
        return f"The repository cannot be read ({exc.strerror})"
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
    # Nothing at all: either all is ignored, or this is an ignored folder of a larger repository.
    return own if code == 0 and (own or _is_repository(folder)) else None


def _is_repository(folder: Path) -> bool:
    return (folder / ".git").exists()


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
