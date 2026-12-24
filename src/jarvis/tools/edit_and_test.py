"""Changing a file and then running the tests, with one press of the key (ADR-0032).

The user sees both on one card: the whole change and the exact command. It is edit_file and
run_tests, one after the other, with every check they have.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from jarvis.tools.base import Capability, ToolError, ToolResult
from jarvis.tools.edit import EditFile
from jarvis.tools.tests import TIMEOUT_S, RunTests

_EDIT = ("path", "old", "new")
_TESTS = {"tests": "path", "test_name": "name", "runner": "runner"}  # ours: the one of run_tests


class EditAndTest:
    name = "edit_and_test"
    description = (
        "Change a text file as edit_file does, then run the project's tests, with one press of the "
        "user's approval key for both. For code that has tests, use this instead of edit_file."
    )
    capability = Capability.EXECUTE  # the stricter of the two
    timeout_s = TIMEOUT_S
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            **EditFile.parameters["properties"],
            **{ours: RunTests.parameters["properties"][name] for ours, name in _TESTS.items()},
        },
        "required": list(_EDIT),
    }

    def __init__(self, edit: EditFile, tests: RunTests) -> None:
        self._edit = edit
        self._tests = tests

    def preview(self, args: Mapping[str, Any]) -> str:
        return self.snapshot(args)[0]

    def snapshot(self, args: Mapping[str, Any]) -> tuple[str, str]:
        change, mark = self._edit.snapshot(_change(args))
        tests, plan = self._tests.snapshot(_which(args))
        return f"{change}\n\nand after that:\n{tests}", f"{mark}\n{plan}"

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        allowed = self._tests.snapshot(_which(args))  # what the user has allowed
        await self._edit.run(_change(args))

        async def test() -> ToolResult:
            """The change may be to what decides on the command: package.json, or a new venv."""
            try:
                same = self._tests.snapshot(_which(args)) == allowed
            except ToolError as exc:
                raise ToolError(f"The tests were not run: {exc}") from exc
            if not same:
                raise ToolError(
                    "The tests were not run: with this change that would run something else than "
                    "what the user saw. Call run_tests."
                )
            return await self._tests.run(_which(args))

        return ToolResult(f"Changed {Path(args['path'].strip()).name}.", untrusted=False, then=test)


def _change(args: Mapping[str, Any]) -> dict[str, Any]:
    return {name: args[name] for name in _EDIT if name in args}


def _which(args: Mapping[str, Any]) -> dict[str, Any]:
    return {name: args[ours] for ours, name in _TESTS.items() if ours in args}
