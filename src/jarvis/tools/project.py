"""Switching to another project the user has put on the list."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from jarvis.notes import About, Notes, NotesError
from jarvis.projects import Projects, ProjectsError
from jarvis.tools.base import Capability, ToolError, ToolResult

_HOW = "The user can allow a folder with: jarvis projects add FOLDER"


class SwitchProject:
    name = "switch_project"
    description = "Open another project folder, from those the user has allowed."
    capability = Capability.CONTROL
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {"name": {"type": "string", "description": "The folder's name"}},
        "required": ["name"],
    }

    def __init__(self, projects: Projects, notes: Notes, announce: Callable[[str], None]) -> None:
        self._projects = projects
        self._notes = notes
        self._announce = announce

    def preview(self, args: Mapping[str, Any]) -> str:
        return f"Switch to the project {self._folder(args)}"

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        folder = self._folder(args)
        self._projects.switch(folder)
        self._announce(f"Project: {folder}")
        said = f"{folder.name or folder} is open now. All file tools work there."
        try:
            known = self._notes.told()[About.PROJECT]
        except NotesError:
            known = []
        if known:
            said += "\nYour notes about it, as facts:\n" + "\n".join(f"- {line}" for line in known)
        return ToolResult(said, untrusted=False)

    def _folder(self, args: Mapping[str, Any]) -> Path:
        name = args.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ToolError("'name' must be the name of a project")
        try:
            found = self._projects.find(name)
            names = list(self._projects.allowed())
        except ProjectsError as exc:
            raise ToolError(str(exc)) from exc
        if found.item is None:
            raise ToolError(f"{name!r} is not an allowed project. {_HOW}. Allowed: {names}")
        return found.item
