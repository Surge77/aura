"""Switching to another project the user has put on the list."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from aura.notes import About, Notes, NotesError
from aura.projects import Projects, ProjectsError
from aura.tools.base import Capability, ToolError, ToolResult

_HOW = "The user can allow a folder with: aura projects add FOLDER"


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

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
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
        self._projects.switch(found.item)
        self._announce(f"Project: {found.item}")
        said = f"{found.item.name} is open now. All file tools work there."
        try:
            known = self._notes.told()[About.PROJECT]
        except NotesError:
            known = []
        if known:
            said += "\nYour notes about it, as facts:\n" + "\n".join(f"- {line}" for line in known)
        return ToolResult(said, untrusted=False)
