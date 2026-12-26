"""Which window is meant, and moving it."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping, Sequence
from enum import StrEnum
from typing import Any

from jarvis.names import Found, find, find_only
from jarvis.pc import Pc, PcError, Window
from jarvis.tools.base import Capability, ToolError, ToolResult


class Move(StrEnum):
    SHOW = "show"
    MINIMIZE = "minimize"
    MAXIMIZE = "maximize"
    MINIMIZE_ALL = "minimize_all"


def app_named(name: str, windows: Sequence[Window]) -> Found[str]:
    """The one app of these windows that `name` means."""
    found = find(name, ((w.app, w.app) for w in windows), spare_words=3)
    if found.item is None:  # not first: Google Chrome and Google Chrome Dev are both "chrome"
        by_file = find_only(name, ((w.program, w.app) for w in windows))
        found = by_file if by_file.item else found
    return found


def the_window(pc: Pc, name: object) -> Window:
    """The one of this app that was in front last; without a name, the one in front now."""
    if name is None:
        if (front := pc.front_window()) is None:
            raise ToolError("There is no app in front. Say which one with 'app'.")
        return front
    if not isinstance(name, str) or not name.strip():
        raise ToolError("'app' must be the name of an app")
    windows = pc.open_windows()  # the front one comes first
    found = app_named(name, windows)
    if found.item is None:
        raise ToolError(unclear(f"No window of {name.strip()!r} is open.", found))
    return next(w for w in windows if w.app == found.item)


def unclear(problem: str, found: Found[Any]) -> str:
    if not found.choices:
        return problem
    return (
        f"{problem} Close to it: {'; '.join(found.choices)}. If one of them is clearly meant, call "
        "this again with that exact name, else ask the user."
    )


class MoveWindow:
    name = "window"
    description = (
        "Bring an open app to the front (show), minimize or maximize its window, or show the "
        "desktop (minimize_all). Without app: the window in front."
    )
    capability = Capability.CONTROL
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": [str(move) for move in Move]},
            "app": {"type": "string", "description": "e.g. Visual Studio Code"},
        },
        "required": ["action"],
    }

    def __init__(self, pc: Pc, announce: Callable[[str], None]) -> None:
        self._pc = pc
        self._announce = announce

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        try:
            done = await asyncio.to_thread(self._move, _move_of(args), args.get("app"))
        except PcError as exc:
            raise ToolError(str(exc)) from exc
        self._announce(done)
        return ToolResult(done, untrusted=False)

    def _move(self, move: Move, app: object) -> str:
        if move is Move.MINIMIZE_ALL:
            self._pc.minimize(self._pc.open_windows())
            return "Every window is minimized."
        window = the_window(self._pc, app)
        match move:
            case Move.SHOW:
                self._pc.to_front(window)
                return f"{window.app} is in front."
            case Move.MAXIMIZE:
                self._pc.maximize(window)
                return f"{window.app} is maximized."
            case Move.MINIMIZE:
                self._pc.minimize([window])
                return f"{window.app} is minimized."


def _move_of(args: Mapping[str, Any]) -> Move:
    try:
        return Move(str(args.get("action")))
    except ValueError as exc:
        raise ToolError(f"'action' must be one of {', '.join(Move)}") from exc
