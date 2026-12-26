"""Tool protocol, capability classes and registry.

Adapted from regin `src/regin/tools/base.py` @ a06160a (ADR-0008): same Tool/registry shape, plus
a capability class on every tool, because the policy gate decides by class (ADR-0005).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol, runtime_checkable

from jarvis.voice.base import Picture


class Capability(StrEnum):
    READ = "read"  # inspect the project: allowed inside the root, minus sensitive paths
    EXECUTE = "execute"  # runs code: always needs a physical confirmation
    WRITE = "write"  # changes files: always needs a physical confirmation
    NOTES = "notes"  # changes Jarvis's own notes: not in a turn that read untrusted data (ADR-0025)
    CONTROL = "control"  # reversible things on the PC: a key only after untrusted data
    SCREEN = "screen"  # sends a picture of the user's screen to the model: a confirmation
    LOOKUP = "lookup"  # sends a few words to one fixed service: a key only after untrusted data
    NETWORK = "network"  # sends data to an address that is not fixed: a physical confirmation
    SYSTEM = "system"  # anything on the PC: only if the user has taken the limits off (ADR-0049)


@dataclass(frozen=True)
class ToolResult:
    """What a tool hands back to the model.

    `untrusted` marks output built from files, screens or processes. The session labels it as
    data before it reaches the model; the label is a mitigation, the gate is the defence.

    `then` is the second half of a call that does two things. The first half is done, and this
    result stays true whatever comes of the second.

    `picture` follows the result as a turn of its own, and that is what the model answers: inside
    a result it is too blurred to read (ADR-0041).
    """

    output: str
    untrusted: bool = True
    error: bool = False
    then: Callable[[], Awaitable[ToolResult]] | None = None
    picture: Picture | None = None


class ToolError(Exception):
    """A tool refused or failed in a way the model should hear about (not a crash)."""


class Tool(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def description(self) -> str: ...

    @property
    def capability(self) -> Capability: ...

    @property
    def parameters(self) -> Mapping[str, Any]:
        """JSON Schema for the arguments."""
        ...

    async def run(self, args: Mapping[str, Any]) -> ToolResult: ...


@runtime_checkable
class Previewed(Protocol):
    """A tool that says itself what a call would do. The user decides by this text, so it has to
    be complete, and `run` must do exactly that. ToolError if the arguments make no sense."""

    def preview(self, args: Mapping[str, Any]) -> str: ...


@runtime_checkable
class Bound(Protocol):
    """A tool whose call depends on more than its preview shows. If this has changed when the user
    presses the key, the call is not done."""

    def snapshot(self, args: Mapping[str, Any]) -> tuple[str, str]:
        """The preview, and a mark for all it depends on, from one and the same look."""
        ...


@runtime_checkable
class Graded(Protocol):
    """A tool whose class allows it at once, but not for every call."""

    def needs_key(self, args: Mapping[str, Any]) -> bool: ...


@runtime_checkable
class Slow(Protocol):
    """A tool that may take longer than others."""

    @property
    def timeout_s(self) -> float: ...


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"tool {tool.name!r} is already registered")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return sorted(self._tools)

    def declarations(self) -> list[dict[str, Any]]:
        """Name, description and parameter schema for every tool, for the voice backend."""
        return [
            {"name": t.name, "description": t.description, "parameters": dict(t.parameters)}
            for t in (self._tools[n] for n in self.names())
        ]
