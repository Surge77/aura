"""Changing a file of the project, once the user has seen the change and pressed the key.

The model names the text to replace, not line numbers or a patch: it either is in the file exactly
once or nothing happens. The user sees the difference this makes, all of it.
"""

from __future__ import annotations

import difflib
import hashlib
import os
import re
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jarvis.policy import PathDeniedError, Policy
from jarvis.redact import REDACTED
from jarvis.tools.base import Capability, ToolError, ToolResult

MAX_BYTES = 512_000
MAX_SHOWN_LINES = 60  # the user has to be able to read it in the terminal
MAX_SHOWN_CHARS = 4_000
MAX_COMPARED_LINES = 1_000
_AROUND = 2  # unchanged lines shown before and after a change
_HEADER = re.compile(r"([-+])(\d+)")  # the line numbers in "@@ -4,5 +4,5 @@"
_TOO_LONG = (
    f"Too long to check on the screen: {MAX_SHOWN_LINES} lines and {MAX_SHOWN_CHARS} characters at "
    "most. Make a smaller change."
)
# Without this the model at times says that it is testing the change, and is not.
_NOT_TESTED = "No tests have run since: to test it, call run_tests now."


@dataclass(frozen=True)
class _Change:
    path: Path
    before: bytes
    after: bytes
    shown: str


class EditFile:
    name = "edit_file"
    description = (
        "Change a text file in the project by replacing one piece of text with another. Read that "
        "part of the file first. The user sees the difference and decides with their approval key."
    )
    capability = Capability.WRITE
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Path relative to the project root"},
            "old": {
                "type": "string",
                "description": "The exact text to replace, with its indentation and enough "
                "around it to be in the file only once",
            },
            "new": {"type": "string", "description": "What to put there instead"},
        },
        "required": ["path", "old", "new"],
    }

    def __init__(
        self, policy: Policy, announce: Callable[[str], None], *, off_limits: Sequence[Path] = ()
    ) -> None:
        self._policy = policy
        self._announce = announce
        self._off_limits = off_limits
        self._checked: tuple[dict[str, Any], _Change] | None = None

    def preview(self, args: Mapping[str, Any]) -> str:
        return self.snapshot(args)[0]

    def snapshot(self, args: Mapping[str, Any]) -> tuple[str, str]:
        """With the whole file: the difference shows only the lines around the change. The gate asks
        for this last thing before `run`, which then does this very change and no other."""
        change = self._change(args)
        self._checked = (dict(args), change)
        # The path comes last: it stays in sight however long the change is.
        shown = f"Change a file like this:\n{change.shown}\nin {change.path}"
        return shown, hashlib.sha256(change.before).hexdigest()

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        checked, self._checked = self._checked, None
        change = checked[1] if checked and checked[0] == args else self._change(args)
        try:  # not on a thread: nothing can come between the key, this and the result
            _replace(change)
        except OSError as exc:
            raise ToolError(f"It could not be changed: {exc.strerror}.") from exc
        self._announce(f"Changed {change.path}")
        return ToolResult(f"Changed {change.path.name}. {_NOT_TESTED}", untrusted=False)

    def _change(self, args: Mapping[str, Any]) -> _Change:
        path, old, new = args.get("path"), args.get("old"), args.get("new")
        if not (isinstance(path, str) and isinstance(old, str) and isinstance(new, str)):
            raise ToolError("'path', 'old' and 'new' must be text")
        try:
            target = self._policy.resolve_new(path.strip())
        except PathDeniedError as exc:
            raise ToolError(str(exc)) from exc
        if target in [own.resolve() for own in self._off_limits]:
            raise ToolError("That is one of Jarvis's own files. Only the user can change it.")
        before, text = _read(target, path)
        newline = "\r\n" if "\r\n" in text else "\n"
        old, new = (part.replace("\r\n", "\n").replace("\n", newline) for part in (old, new))
        if REDACTED in old or REDACTED in new:
            raise ToolError("A redacted secret cannot be part of a change: leave that line out.")
        if not old or (found := text.count(old)) == 0:
            raise ToolError(f"{path!r} does not contain that text. Read the file again.")
        if found > 1:
            raise ToolError(f"That text is in {path!r} {found} times. Include more around it.")
        after = text.replace(old, new)
        if after == text:
            raise ToolError("That would change nothing.")
        return _Change(target, before, after.encode(), _difference(text, after))


def _read(target: Path, path: str) -> tuple[bytes, str]:
    if not target.is_file():
        raise ToolError(f"{path!r} is not a file. Use create_file for a new one.")
    try:
        if target.stat().st_size > MAX_BYTES:
            raise ToolError(f"{path!r} is too large to change.")
        raw = target.read_bytes()
        return raw, raw.decode()
    except OSError as exc:
        raise ToolError(f"Cannot read {path!r}: {exc.strerror}.") from exc
    except UnicodeDecodeError as exc:
        raise ToolError(f"{path!r} is not a UTF-8 text file.") from exc


def _difference(before: str, after: str) -> str:
    # Not splitlines(): it hides which lines end how, and splits on characters editors do not.
    old, new = before.split("\n"), after.split("\n")
    # Only the part that differs is compared: difflib can take seconds for a whole file.
    most = min(len(old), len(new))
    start = next((n for n in range(most) if old[n] != new[n]), most)
    end = next((n for n in range(most - start) if old[-1 - n] != new[-1 - n]), most - start)
    start, end = max(0, start - _AROUND), max(0, end - _AROUND)
    old, new = old[start : len(old) - end], new[start : len(new) - end]
    if max(len(old), len(new)) > MAX_COMPARED_LINES:
        raise ToolError(_TOO_LONG)
    compared = difflib.unified_diff(old, new, n=_AROUND, lineterm="")
    lines = [_HEADER.sub(lambda m: f"{m[1]}{int(m[2]) + start}", line) if line[:2] == "@@"
             else line.rstrip("\r") for line in compared][2:]  # fmt: skip
    shown = "\n".join(lines)
    if len(lines) > MAX_SHOWN_LINES or len(shown) > MAX_SHOWN_CHARS:
        raise ToolError(_TOO_LONG)
    return shown


def _replace(change: _Change) -> None:
    """All or nothing, and not if the file has changed since it was read. Windows cannot compare and
    replace in one step: what another program saves between the two lines is lost."""
    handle, name = tempfile.mkstemp(dir=change.path.parent, suffix=".tmp")
    temporary = Path(name)
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(change.after)
        if change.path.read_bytes() != change.before:
            raise ToolError("The file has just been changed by something else. Read it again.")
        temporary.replace(change.path)
    finally:
        temporary.unlink(missing_ok=True)
