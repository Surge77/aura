"""NOTES tools: AURA's own notes, and nothing else on the machine (ADR-0025).

`announce` shows every change to the user, whatever the model says about it.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from aura.notes import About, Notes, NotesError
from aura.tools.base import Capability, ToolResult


class Remember:
    name = "remember"
    description = (
        "Save one short note that you will know in every later conversation. Only when the user "
        "asks you to remember something, or agrees when you offer."
    )
    capability = Capability.NOTES
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "note": {
                "type": "string",
                "description": "One sentence that makes sense on its own, such as 'Prefers "
                "short answers.' or 'The release is planned for 3 March 2027.'",
            },
            "about": {
                "type": "string",
                "enum": [str(a) for a in About],
                "description": "'project' if it only matters in this project, else 'user'",
            },
        },
        "required": ["note", "about"],
    }

    def __init__(self, notes: Notes, announce: Callable[[str], None]) -> None:
        self._notes = notes
        self._announce = announce

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        note, about = args.get("note"), args.get("about", str(About.USER))
        if not isinstance(note, str) or about not in list(About):
            return ToolResult("'note' must be text and 'about' user or project", False, error=True)
        try:
            saved = self._notes.add(note, About(about))
        except NotesError as exc:
            return ToolResult(str(exc), untrusted=False, error=True)
        self._announce(f"Remembered: {saved}")
        return ToolResult("Saved.", untrusted=False)


class Forget:
    name = "forget"
    description = "Delete one of your saved notes, when the user asks you to or it is wrong."
    capability = Capability.NOTES
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "note": {"type": "string", "description": "The note, or words only it contains"}
        },
        "required": ["note"],
    }

    def __init__(self, notes: Notes, announce: Callable[[str], None]) -> None:
        self._notes = notes
        self._announce = announce

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        note = args.get("note")
        if not isinstance(note, str):
            return ToolResult("'note' must be text", untrusted=False, error=True)
        try:
            removed = self._notes.remove(note)
        except NotesError as exc:
            return ToolResult(str(exc), untrusted=False, error=True)
        self._announce(f"Forgot: {removed}")
        return ToolResult("Deleted.", untrusted=False)
