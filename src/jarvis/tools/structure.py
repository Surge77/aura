"""READ tool: what uses what in a JavaScript or TypeScript project, from Traverse (ADR-0031).

Traverse resolves the imports of the whole project, which the model cannot do by reading a file or
two. It is a program of its own: only there if the user has said where, and it keeps its index in
the project's `.traverse` folder.
"""

from __future__ import annotations

import asyncio
import json
import shutil
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, cast

from jarvis.mcp import McpError, McpServer
from jarvis.policy import Policy
from jarvis.redact import redact
from jarvis.tools.base import Capability, ToolError, ToolResult
from jarvis.tools.git import why_not_git

VARIABLE = "JARVIS_TRAVERSE"
TIMEOUT_S = 90.0  # more than starting and answering take at most
MAX_LISTED = 30
MAX_CHARS = 6_000
MAX_TARGET = 300
_QUESTIONS = {
    "callers": "find_references",
    "used_by": "find_dependents",
    "uses": "find_dependencies",
    "impact": "analyze_impact",
}
_LEFT_OUT = {"indexedAt"}
_IN_OUR_WORDS = {", or search_symbols to find it": ""} | {
    theirs: f"the question {ours}" for ours, theirs in _QUESTIONS.items()
}
_MARKERS = ("package.json", "tsconfig.json", "jsconfig.json")


def traverse(env: Mapping[str, str]) -> Sequence[str] | None:
    """The command that starts it, if the user has set one up. ValueError if that cannot work."""
    if not (named := env.get(VARIABLE, "").strip()):
        return None
    script, node = Path(named), shutil.which("node")
    if not script.is_file() or script.suffix not in (".js", ".mjs"):
        raise ValueError(f"{VARIABLE} must be the path of traverse.js, not {named!r}")
    if node is None:
        raise ValueError(f"{VARIABLE} is set, but Node.js is not installed")
    return (node, str(script.resolve()), "mcp", "-C")


class CodeLinks:
    name = "code_links"
    description = (
        "What uses what in a JavaScript or TypeScript project, from an index of all imports: "
        "complete, unlike reading or searching files. Use it, and not search_project, for: what "
        "breaks if this changes, who calls it, what depends on it."
    )
    capability = Capability.READ
    timeout_s = TIMEOUT_S
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "question": {
                "type": "string",
                "enum": list(_QUESTIONS),
                "description": (
                    "callers: where a function or class is used. used_by, uses: the files that "
                    "need a file, or that it needs. impact: all a change can reach, with tests"
                ),
            },
            "target": {
                "type": "string",
                "description": "A file (src/cart.ts), a function in it (src/cart.ts#add) or a name",
            },
        },
        "required": ["question", "target"],
    }

    def __init__(self, policy: Policy, command: Sequence[str]) -> None:
        self._policy = policy
        self._command = command
        self._server: McpServer | None = None
        self._choosing = asyncio.Lock()

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        question, target = args.get("question"), args.get("target")
        if not isinstance(question, str) or question not in _QUESTIONS:
            raise ToolError(f"'question' must be one of {', '.join(_QUESTIONS)}")
        if not isinstance(target, str) or not 0 < len(target.strip()) <= MAX_TARGET:
            raise ToolError("'target' must be a file or a name")
        server = await self._for_project(self._policy.project_root.resolve())
        try:
            answer = await server.call(_QUESTIONS[question], {"target": target.strip()})
        except McpError as exc:
            raise ToolError(f"Traverse does not work: {exc}. Look in the files instead.") from exc
        text = _brief(answer.text)
        if answer.error:  # it advises to use tools that Jarvis does not have by that name
            for theirs, ours in _IN_OUR_WORDS.items():
                text = text.replace(theirs, ours)
        return ToolResult(redact(text).text, error=answer.error)

    async def aclose(self) -> None:
        async with self._choosing:
            if self._server is not None:
                await self._server.close()
            self._server = None

    async def _for_project(self, root: Path) -> McpServer:
        async with self._choosing:
            if not any((root / name).is_file() for name in _MARKERS):
                raise ToolError("This is no JavaScript or TypeScript project: look in the files.")
            if why := await why_not_git(root):  # Traverse asks git about the project
                raise ToolError(why)
            if self._server is not None and self._server.cwd != root:
                await self._server.close()
                self._server = None
            if self._server is None:
                self._server = McpServer([*self._command, str(root)], root)
            return self._server


def _brief(text: str) -> str:
    try:
        said: object = json.loads(text)
    except ValueError:
        said = None
    if isinstance(said, dict):
        known = cast("dict[str, object]", said)
        kept = {key: _short(value) for key, value in known.items() if key not in _LEFT_OUT}
        text = json.dumps(kept, ensure_ascii=False)
    return text if len(text) <= MAX_CHARS else f"{text[:MAX_CHARS]}... (the rest is left out)"


def _short(value: object) -> object:
    """Long lists say how long they are: "used in 212 files" needs no 212 names."""
    if isinstance(value, dict):
        return {key: _short(item) for key, item in cast("dict[str, object]", value).items()}
    if not isinstance(value, list):
        return value
    items = cast("list[object]", value)
    more = len(items) - MAX_LISTED
    return [_short(item) for item in items[:MAX_LISTED]] + (
        [f"and {more} more"] if more > 0 else []
    )
