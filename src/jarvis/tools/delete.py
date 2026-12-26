"""Deleting files and folders anywhere on the PC, into the Recycle Bin (ADR-0049)."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, cast

from jarvis.pc import Pc, PcError
from jarvis.policy import Policy, leaves
from jarvis.tools.base import Capability, ToolError, ToolResult
from jarvis.tools.never import too_much

MAX_FOUND = 500
_NAMED = 5  # in the answer


class DeleteFiles:
    name = "delete_files"
    description = (
        "Put files or folders anywhere on the PC into the Recycle Bin, from where the user can "
        "take them back."
    )
    capability = Capability.SYSTEM
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "paths": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Full paths, or relative to the project. The last part may hold *",
            }
        },
        "required": ["paths"],
    }

    def __init__(
        self,
        policy: Policy,
        pc: Pc,
        announce: Callable[[str], None],
        *,
        off_limits: Sequence[Path] = (),
    ) -> None:
        self._policy = policy
        self._pc = pc
        self._announce = announce
        self._off_limits = off_limits

    def preview(self, args: Mapping[str, Any]) -> str:
        return "Put into the Recycle Bin:\n" + "\n".join(str(path) for path in self._found(args))

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        found = await asyncio.to_thread(self._found, args)
        try:
            await asyncio.to_thread(self._pc.recycle, found)
        except PcError as exc:
            raise ToolError(str(exc)) from exc
        names = ", ".join(path.name for path in found[:_NAMED])
        more = f" and {len(found) - _NAMED} more" if len(found) > _NAMED else ""
        self._announce(f"Into the Recycle Bin: {names}{more}")
        return ToolResult(f"In the Recycle Bin: {names}{more}.")

    def _found(self, args: Mapping[str, Any]) -> list[Path]:
        paths = args.get("paths")
        if not isinstance(paths, list) or not paths:
            raise ToolError("'paths' must be a list of paths")
        found: list[Path] = []
        for path in cast("list[object]", paths):
            if not isinstance(path, str) or not path.strip():
                raise ToolError("'paths' must be a list of paths")
            found += self._meant(path.strip())
        found = list(dict.fromkeys(found))
        if len(found) > MAX_FOUND:
            raise ToolError(f"These are {len(found)} files. Name the folder instead.")
        return found

    def _meant(self, path: str) -> list[Path]:
        """Links are not followed: the link goes, not what it leads to."""
        root = self._policy.project_root.resolve()
        full = Path(os.path.normpath(root / os.path.expandvars(path)))
        if full.drive.startswith("\\") or leaves(full.parent, full.drive.lower()):
            raise ToolError(f"{path!r} is not on this PC.")
        there = sorted(full.parent.glob(full.name)) if "*" in full.name else [full]
        there = [each for each in there if os.path.lexists(each)]
        if not there:
            raise ToolError(f"There is no {path!r}.")
        for each in there:
            if too_much(each):
                raise ToolError(f"Jarvis never deletes {each}: too much would be gone.")
            if any(own == each or own.is_relative_to(each) for own in self._off_limits):
                raise ToolError(f"Jarvis's own files are in {each}. Only the user can delete it.")
        return there
