"""Running the project's tests, once the user has pressed the key.

Tests are the project's own code and may do anything the user can. So the user sees the exact
command first, the model can only choose which tests, and Jarvis's own keys are not passed on.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from subprocess import list2cmdline
from typing import Any, cast

from jarvis.platform import processes
from jarvis.policy import PathDeniedError, Policy
from jarvis.redact import redact
from jarvis.tools.base import Capability, ToolError, ToolResult
from jarvis.tools.environment import for_others
from jarvis.tools.find_tests import may_exist

TIMEOUT_S = 100.0  # the voice service hangs up on a conversation silent for 120 s
MAX_CHARS = 6_000  # about 2,000 tokens
_START_CHARS = 1_000
_OPTIONS = ("-q", "--tb=short", "--color=no")
_NAME = re.compile(r"\w[\w ]{0,99}")  # part of a test's name, or several with "and", "or", "not"
_NONE_FOUND = 5  # pytest's exit code
_NO_MATCH = "No test has that in its name. Look in the test files for the right one."
_NOTHING_RAN = "pytest found no tests there."
_NO_TESTS = "no test specified"  # what `npm init` writes


@dataclass(frozen=True)
class _Plan:
    command: tuple[str, ...]
    root: Path
    scripts: tuple[tuple[str, str], ...] = ()  # what npm will run: each with its name


class RunTests:
    name = "run_tests"
    description = (
        "Run the current project's tests and get their output, to find out what fails and why. "
        "The user decides with their approval key. Run as few as answer the question."
    )
    capability = Capability.EXECUTE
    timeout_s = TIMEOUT_S
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "A Python test file or folder. Default: all"},
            "name": {
                "type": "string",
                "description": "Part of the name of a Python test. Look it up, do not guess",
            },
            "runner": {
                "type": "string",
                "enum": ["pytest", "npm"],
                "description": "If both",
            },
        },
    }

    def __init__(self, policy: Policy) -> None:
        self._policy = policy

    def preview(self, args: Mapping[str, Any]) -> str:
        return self.snapshot(args)[0]

    def snapshot(self, args: Mapping[str, Any]) -> tuple[str, str]:
        """The plan itself goes with the text: two different ones can read the same."""
        plan = self._plan(args)
        scripts = "".join(f"\nnpm's {name} is: {body}" for name, body in plan.scripts)
        shown = (
            f"Run the project's tests. This runs code from the project:\n"
            f"{list2cmdline(plan.command)}{scripts}\nin {plan.root}"
        )
        return shown, repr(plan)

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        plan = self._plan(args)
        try:
            done = await processes.run(plan.command, plan.root, for_others(os.environ))
        except OSError as exc:
            raise ToolError(f"The tests could not be started: {exc.strerror}.") from exc
        if done.code == _NONE_FOUND and "pytest" in plan.command:
            raise ToolError(_NO_MATCH if "-k" in plan.command else _NOTHING_RAN)
        verdict = "The tests passed" if done.code == 0 else "The tests did not pass"
        return ToolResult(f"{verdict} (exit code {done.code}).\n{_shortened(done.output)}")

    def _plan(self, args: Mapping[str, Any]) -> _Plan:
        root = self._policy.project_root.resolve()
        path, name, runner = (_text(args, key) for key in ("path", "name", "runner"))
        scripts = _npm_scripts(root)
        if runner not in ("", "pytest", "npm"):
            raise ToolError("'runner' must be pytest or npm")
        if runner == "npm" or (not runner and not path and scripts and not _uses_pytest(root)):
            if not scripts:
                raise ToolError("This project's package.json has no test script.")
            if path or name:
                raise ToolError("With npm only all tests can be run: leave out path and name.")
            return _Plan(_npm(), root, scripts)
        if not (path or runner == "pytest" or _uses_pytest(root)):
            raise ToolError("No pytest or npm tests were found in this project.")
        command = [*_python(root), "-m", "pytest", *_OPTIONS]
        target = self._target(path) if path else None
        if name:
            if not _NAME.fullmatch(name):
                raise ToolError("'name' must be words from the test's name")
            words = name.split()
            plain = not {"and", "or", "not"} & set(words)
            if plain and not may_exist(words, root, target):
                raise ToolError(_NO_MATCH)
            command += ["-k", (" and " if plain else " ").join(words)]
        if target:  # with .\, so that it is never mistaken for an option
            command.append(f".{os.sep}{target.relative_to(root)}")
        return _Plan(tuple(command), root)

    def _target(self, path: str) -> Path:
        try:
            target = self._policy.resolve(path)
        except PathDeniedError as exc:
            raise ToolError(str(exc)) from exc
        if not (target.is_dir() or (target.is_file() and target.suffix == ".py")):
            raise ToolError(f"{path!r} is not a Python test file or a folder")
        return target


def _text(args: Mapping[str, Any], key: str) -> str:
    value = args.get(key) or ""
    if not isinstance(value, str):
        raise ToolError(f"{key!r} must be text")
    return value.strip()


def _uses_pytest(root: Path) -> bool:
    if any((root / name).is_file() for name in ("pytest.ini", "conftest.py")):
        return True
    with_tests = (folder for folder in (root, root / "tests", root / "test") if folder.is_dir())
    return any(
        next(folder.glob(names), None)
        for folder in with_tests
        for names in ("test_*.py", "*_test.py")
    )


def _python(root: Path) -> Sequence[str]:
    """The project's own environment, else the Python the user has installed; never Jarvis's."""
    for folder in (".venv", "venv"):
        if (python := root / folder / "Scripts" / "python.exe").is_file():
            return [str(python)]
    if launcher := shutil.which("py"):
        return [launcher, "-3"]
    python = shutil.which("python")
    if python and not Path(python).is_relative_to(sys.prefix):
        return [python]
    raise ToolError("No Python was found for this project: it has no .venv folder.")


def _npm_scripts(root: Path) -> tuple[tuple[str, str], ...]:
    try:
        package: object = json.loads((root / "package.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ()
    if not isinstance(package, dict):
        return ()
    scripts = cast("dict[str, object]", package).get("scripts")
    if not isinstance(scripts, dict):
        return ()
    scripts = cast("dict[str, object]", scripts)
    # npm runs the ones before and after it unasked, so the user sees them too.
    named = [(name, scripts.get(name)) for name in ("pretest", "test", "posttest")]
    test = named[1][1]
    if not isinstance(test, str) or _NO_TESTS in test:
        return ()
    return tuple((name, body) for name, body in named if isinstance(body, str))


def _npm() -> tuple[str, ...]:
    """Without npm.cmd, which would hand the command line to a shell."""
    node, npm = shutil.which("node"), shutil.which("npm")
    if node and npm:
        script = Path(npm).parent / "node_modules" / "npm" / "bin" / "npm-cli.js"
        if script.is_file():
            return (node, str(script), "test")
    raise ToolError("npm is not installed.")


def _shortened(output: str) -> str:
    """Redacted first, so that no secret can straddle the cut."""
    text = redact(output).text.strip()
    if len(text) <= MAX_CHARS:
        return text
    end = text[_START_CHARS - MAX_CHARS :]
    return f"{text[:_START_CHARS]}\n... (output left out)\n{end}"
