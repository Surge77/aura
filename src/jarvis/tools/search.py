"""READ tool: every place in the project that has a text, from all files at once (ADR-0034)."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from jarvis.policy import PathDeniedError, Policy
from jarvis.tokens import estimate_tokens
from jarvis.tools.base import Capability, ToolError, ToolResult
from jarvis.tools.fs import MAX_FILE_BYTES, PIECE_TOKENS
from jarvis.tools.git import listed_files
from jarvis.tools.scan import KEPT_LINES, Found, Hit, Limit, files_in, look

TIME_LIMIT_S = 10.0  # the user is waiting
MAX_TEXT = 200
MAX_RENAMED = 5
MAX_LIST_TOKENS = 300  # of names, in one of the two lines with several
_MAX_WORDS = 8  # that may be written together: with a hundred, one file takes a second
_LINES_A_FILE = (KEPT_LINES, 4, 2, 1)  # as many as there is room for with all files listed
_ELSEWHERE = "It may be there by another name: try a shorter or another word, or list the files."
# Where one name is written in different ways: with tax, with_tax, with-tax, withTax. The user says
# it, and nobody can hear which it is.
_JOINT = r"[ _\-]"
_JOINTS = re.compile(rf"{_JOINT}+|(?<=[a-z0-9])(?=[A-Z])")


class SearchProject:
    name = "search_project"
    description = (
        "Search all files of the project at once for a text, ignoring case: every file and line "
        "that has it, and how many. Use it to find where something is, or every place that uses "
        "it."
    )
    capability = Capability.READ
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "text": {
                "type": "string",
                "description": "A name or a few words as they stand in the file, not a pattern",
            },
            "path": {"type": "string", "description": "Only in this folder or file. Default: all"},
        },
        "required": ["text"],
    }

    def __init__(self, policy: Policy, *, time_limit_s: float = TIME_LIMIT_S) -> None:
        self._policy = policy
        self._time_limit_s = time_limit_s

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        text, path = _text(args), args.get("path") or "."
        if not isinstance(path, str):
            raise ToolError("'path' must be text")
        policy = Policy(self._policy.project_root)  # the user may switch projects meanwhile
        try:
            target = policy.resolve(path)
        except PathDeniedError as exc:
            raise ToolError(str(exc)) from exc
        if not target.exists():
            raise ToolError(f"{path!r} does not exist")
        limit = Limit(self._time_limit_s)
        listed = await listed_files(target) if target.is_dir() else None
        try:
            return await asyncio.to_thread(_search, policy, target, listed, text, limit)
        finally:
            limit.stop()


def _text(args: Mapping[str, Any]) -> str:
    text = args.get("text")
    if not isinstance(text, str) or not 2 <= len(text.strip()) <= MAX_TEXT:
        raise ToolError(f"'text' must be 2 to {MAX_TEXT} characters")
    if "\n" in text.strip():
        raise ToolError("'text' must be a single line")
    return text.strip()


def _search(
    policy: Policy, target: Path, listed: Sequence[str] | None, text: str, limit: Limit
) -> ToolResult:
    files = files_in(target, policy.project_root.resolve(), listed, limit)
    # Out of time before it was even clear which files there are; git tells it all at once.
    unlisted = listed is None and limit.reached
    found = look(policy, files, re.compile(re.escape(text), re.IGNORECASE), limit)
    words = [re.escape(word) for word in _JOINTS.split(text) if word]
    if not found.hits and not found.left and 1 < len(words) <= _MAX_WORDS:
        close = look(policy, files, re.compile(f"{_JOINT}?".join(words), re.IGNORECASE), limit)
        if close.hits:
            return _report(close, f"nothing has exactly {text!r}, but this is close; ")
        if close.left:  # it finds all that the first one finds, so this is how far it got
            found = close
        elif not found.names:
            found.names, found.more_names = close.names, close.more_names
    if found.hits:
        return _report(found, "")
    left_out = "folders like node_modules" if listed is None else "what git ignores"
    scope = f"{_scope(found, unlisted)}; not {left_out}, binary or secret files"
    nothing = f"No file contains {text!r} ({scope})."
    if found.names:
        return ToolResult("\n".join([nothing, *_names(found)]))
    # Nothing in this comes from the project.
    return ToolResult(f"{nothing}\n{_ELSEWHERE}", untrusted=False)


def _report(found: Found, about: str) -> ToolResult:
    lines = sum(hit.count for hit in found.hits)
    head = f"[{about}{_many(lines, 'line')} in {_many(len(found.hits), 'file')}; {_scope(found)}]"
    around = [head, *_renamed(found), *_names(found)]
    room = PIECE_TOKENS - sum(estimate_tokens(line) + 1 for line in around)
    return ToolResult("\n".join([*around, *_fitting(found.hits, room)]))


def _scope(found: Found, unlisted: bool = False) -> str:
    """What the answer rests on: "nothing uses it" is only worth as much as that."""
    said = [f"{_many(found.searched, 'file')} searched"]
    if unlisted:
        said.append("stopped before all files were even listed: search in one folder")
    elif found.left:
        said.append(
            f"stopped before {found.left} more: search in one folder, or for something rarer"
        )
    if found.cut:
        said.append(f"of {found.cut} long ones only the first {MAX_FILE_BYTES // 1000} kB")
    if found.folders:
        said.append(f"{_many(len(found.folders), 'folder')} with a repository of its own left out")
    return "; ".join(said)


def _renamed(found: Found) -> list[str]:
    """Who uses it under another name has no line here, and the model does not think of that."""
    others = {name: hit.name for hit in found.hits for name in hit.renamed if name != "default"}
    if not others:
        return []
    said = _some([f"{name} (by {file})" for name, file in others.items()][:MAX_RENAMED])
    return [f"Not complete: it is passed on under another name, search for that too: {said}"]


def _names(found: Found) -> list[str]:
    if not found.names:
        return []
    return [f"In the names of files: {_some(found.names, found.more_names)}"]


def _some(names: Sequence[str], more: int = 0) -> str:
    """As many as there is room for, but at least one."""
    kept, room = list[str](), MAX_LIST_TOKENS
    for name in names:
        room -= estimate_tokens(name) + 1
        if room < 0 and kept:
            break
        kept.append(name)
    more += len(names) - len(kept)
    return ", ".join(kept) + (f" and {more} more" if more else "")


def _fitting(hits: Sequence[Hit], most_tokens: int) -> list[str]:
    """All files if possible, with fewer lines of each if need be."""
    shown: list[str] = []
    for most in _LINES_A_FILE:
        shown, room = [], most_tokens
        for number, hit in enumerate(hits):
            of = f" ({hit.count} lines, the first {most})" if hit.count > most else ""
            block = [f"{hit.name}{of}", *(f"  {n}: {line}" for n, line in hit.lines[:most])]
            room -= sum(estimate_tokens(line) + 1 for line in block)
            if room < 0:
                shown.append(f"... and {_many(len(hits) - number, 'more file')}")
                break
            shown += block
        else:
            break
    return shown


def _many(count: int, what: str) -> str:
    return f"{count} {what}{'' if count == 1 else 's'}"
