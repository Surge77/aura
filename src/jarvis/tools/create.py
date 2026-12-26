"""Creating a new text file, once the user has seen all of it and pressed the key.

Never over an existing one. In the project, or on the desktop or in the documents: somewhere the
user finds it again.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jarvis.pc import Folder, Pc, PcError
from jarvis.policy import PathDeniedError, Policy
from jarvis.tools.base import Capability, ToolError, ToolResult

PROJECT = "project"
FOLDERS = (Folder.DESKTOP, Folder.DOCUMENTS)
MAX_CHARS = 3_000
MAX_LINES = 40  # the user has to be able to read it in the terminal


@dataclass(frozen=True)
class _File:
    path: Path
    text: str


class CreateFile:
    name = "create_file"
    description = (
        "Create a new text file with a short text. The user sees all of it and decides with their "
        "approval key. It cannot change or replace a file that exists."
    )
    capability = Capability.WRITE
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "folder": {
                "type": "string",
                "enum": [PROJECT, *(str(folder) for folder in FOLDERS)],
                "description": "Default: documents for personal notes, project for code",
            },
            "name": {"type": "string", "description": "e.g. shopping.txt or docs/ideas.md"},
            "text": {"type": "string"},
        },
        "required": ["folder", "name", "text"],
    }

    def __init__(
        self,
        policy: Policy,
        pc: Pc,
        announce: Callable[[str], None],
        *,
        off_limits: Sequence[Path] = (),  # Jarvis's own files: they grant or change what it may do
    ) -> None:
        self._off_limits = off_limits
        self._policy = policy
        self._pc = pc
        self._announce = announce

    def preview(self, args: Mapping[str, Any]) -> str:
        """The path comes last: it stays in sight however long the text is."""
        file = self._file(args)
        text = "\n".join(f"> {line}" for line in file.text.removesuffix("\n").split("\n"))
        return f"Create a file with this in it:\n{text}\nas {file.path}"

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        file = self._file(args)
        try:
            _write(file)  # not on a thread: nothing can come between the key and the result
        except FileExistsError as exc:
            raise ToolError(f"{file.path.name} exists already.") from exc
        except OSError as exc:
            raise ToolError(f"It could not be created: {exc.strerror}.") from exc
        self._announce(f"Created {file.path}")
        return ToolResult(f"Created {file.path.name}.", untrusted=False)

    def _file(self, args: Mapping[str, Any]) -> _File:
        name, text, folder = args.get("name"), args.get("text"), args.get("folder")
        if not isinstance(name, str) or not name.strip() or not isinstance(text, str):
            raise ToolError("'name' and 'text' must be text")
        text = text.replace("\r\n", "\n").rstrip("\n") + "\n"
        if len(text) > MAX_CHARS or text.count("\n") > MAX_LINES:
            raise ToolError(
                f"Too long to check on the screen: {MAX_LINES} lines and {MAX_CHARS} characters "
                "at most. Make it shorter."
            )
        try:
            policy = self._policy
            if folder != PROJECT:
                if folder not in FOLDERS:
                    raise ValueError(folder)
                policy = Policy(self._pc.folder(Folder(str(folder))))
            path = policy.resolve_new(name.strip())
        except ValueError as exc:
            raise ToolError("'folder' must be project, desktop or documents") from exc
        except (PathDeniedError, PcError) as exc:
            raise ToolError(str(exc)) from exc
        if path in [own.resolve() for own in self._off_limits]:
            raise ToolError("That is one of Jarvis's own files. Only the user can create it.")
        if path.exists():
            raise ToolError(f"{path.name} exists already. Choose another name.")
        return _File(path, text)


def _write(file: _File) -> None:
    file.path.parent.mkdir(parents=True, exist_ok=True)
    out = file.path.open("x", encoding="utf-8", newline="")  # x: never over another file
    try:
        with out:
            out.write(file.text)
    except OSError:
        file.path.unlink(missing_ok=True)  # ours, and only half of it
        raise
