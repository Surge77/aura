"""Clicking, pressing keys and scrolling in any app, without limits (ADR-0050).

A thing to click is meant by its name, which Windows knows the exact place of. Only what has no
name, such as a drawing, is meant by its place in the picture the model has just seen.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from typing import Any

from jarvis.names import find
from jarvis.pc import Pc, PcError
from jarvis.tools.base import Capability, ToolError, ToolResult
from jarvis.tools.repeat import Repeat
from jarvis.tools.window import the_window

MAX_TIMES = 30
_WAYS = {"left": ("left", 1), "right": ("right", 1), "double": ("left", 2)}
_LISTED = 40  # names, if none was meant
_APP = {"type": "string", "description": "Default: the window in front"}
_LOOK = "What came of it is on the screen: look_at_screen, if it matters."
_FIRST = ("button", "link", "tab", "menu entry", "checkbox", "option", "field", "entry", "list")


class Click:
    name = "click"
    description = (
        "Click something in the window in front: a button, link, field, tab or menu, by the name "
        "it has on the screen. Only if it has no name, x and y in the last picture instead."
    )
    capability = Capability.SYSTEM
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "on": {"type": "string", "description": "Its name, e.g. Send"},
            "x": {"type": "number", "description": "0 is the left edge of the picture, 1000 right"},
            "y": {"type": "number", "description": "0 is the top of the picture, 1000 the bottom"},
            "how": {"type": "string", "enum": [*_WAYS], "description": "Default: left"},
            "app": _APP,
        },
    }

    def __init__(self, pc: Pc, announce: Callable[[str], None]) -> None:
        self._pc = pc
        self._announce = announce
        self._repeat = Repeat()

    def preview(self, args: Mapping[str, Any]) -> str:
        where = repr(args["on"]) if args.get("on") else f"at {args.get('x')}, {args.get('y')}"
        return (
            f"Click {where} ({args.get('how', 'left')}) in {args.get('app') or 'the front window'}"
        )

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        if self._repeat.is_one(self.preview(args)):
            return ToolResult("That is clicked already.", untrusted=False)
        self._repeat.done(self.preview(args))
        try:
            done = await asyncio.to_thread(self._click, args)
        except (PcError, ToolError) as exc:
            self._repeat = Repeat()
            raise ToolError(str(exc)) from exc
        self._announce(f"Clicked {done}")
        return ToolResult(f"Clicked {done}. {_LOOK}")

    def _click(self, args: Mapping[str, Any]) -> str:
        button, times = _WAYS.get(str(args.get("how", "left")), (None, 0))
        if button is None:
            raise ToolError(f"'how' must be one of {', '.join(_WAYS)}")
        if args.get("app") is not None:
            self._pc.to_front(the_window(self._pc, args["app"]))
        name = args.get("on")
        if name is None:
            x, y = self._pc.on_picture(_thousandth(args, "x"), _thousandth(args, "y"))
            what = "there"
        else:
            x, y, what = self._thing(str(name))
        self._pc.click(x, y, button=button, times=times)
        return what

    def _thing(self, name: str) -> tuple[int, int, str]:
        # What is made to be clicked comes first: a button and the text in it have the same name.
        order = {kind: number for number, kind in enumerate(_FIRST)}
        things = sorted(self._pc.things_in_front(), key=lambda t: order.get(t.kind, len(order)))
        found = find(name, ((thing.name, thing) for thing in things), spare_words=3)
        if (thing := found.item) is not None:
            return thing.x, thing.y, f"the {thing.kind} {thing.name[:80]!r}"
        names = found.choices or tuple(dict.fromkeys(t.name[:40] for t in things))[:_LISTED]
        there = "; ".join(names) or "nothing with a name"
        raise ToolError(
            f"Nothing called {name!r} is there. There is: {there}. Take one of these, or "
            "look_at_screen and click with x and y."
        )


class PressKeys:
    name = "press_keys"
    description = (
        "Press a key or a combination in the window in front, as in ctrl+s, alt+f4, win+e, esc, "
        "enter, down. For text use type_text."
    )
    capability = Capability.SYSTEM
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "keys": {"type": "string"},
            "times": {"type": "integer", "description": "Default: once"},
            "app": _APP,
        },
        "required": ["keys"],
    }

    def __init__(self, pc: Pc, announce: Callable[[str], None]) -> None:
        self._pc = pc
        self._announce = announce

    def preview(self, args: Mapping[str, Any]) -> str:
        where = args.get("app") or "the front window"
        return f"Press {args.get('keys')} ({args.get('times', 1)} times) in {where}"

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        keys, times = args.get("keys"), _count(args, "times", 1)
        if not isinstance(keys, str) or not keys.strip():
            raise ToolError("'keys' must be keys, such as ctrl+s")
        try:
            await asyncio.to_thread(self._press, keys, times, args.get("app"))
        except (PcError, ValueError) as exc:
            raise ToolError(f"Not pressed: {exc}") from exc
        self._announce(f"Pressed {keys}" + (f" {times} times" if times > 1 else ""))
        return ToolResult(f"Pressed. {_LOOK}", untrusted=False)

    def _press(self, keys: str, times: int, app: object) -> None:
        if app is not None:
            self._pc.to_front(the_window(self._pc, app))
        self._pc.press_keys(keys, times)


class Scroll:
    name = "scroll"
    description = "Scroll the window in front up or down, as with the mouse wheel."
    capability = Capability.SYSTEM
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "direction": {"type": "string", "enum": ["up", "down"]},
            "steps": {"type": "integer", "description": "5 is about one screen. Default: 5"},
        },
        "required": ["direction"],
    }

    def __init__(self, pc: Pc) -> None:
        self._pc = pc

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        if (direction := args.get("direction")) not in ("up", "down"):
            raise ToolError("'direction' must be up or down")
        steps = _count(args, "steps", 5)
        try:
            await asyncio.to_thread(self._scroll, steps if direction == "up" else -steps)
        except PcError as exc:
            raise ToolError(str(exc)) from exc
        return ToolResult(f"Scrolled {direction}. {_LOOK}", untrusted=False)

    def _scroll(self, notches: int) -> None:
        self._pc.scroll(notches, *self._pc.on_picture(500, 500))


def _thousandth(args: Mapping[str, Any], key: str) -> float:
    value = args.get(key)
    if isinstance(value, bool) or not isinstance(value, int | float) or not 0 <= value <= 1000:
        raise ToolError("Say what to click with 'on', or with 'x' and 'y' from 0 to 1000.")
    return value


def _count(args: Mapping[str, Any], key: str, usual: int) -> int:
    value = args.get(key, usual)
    if isinstance(value, bool) or not isinstance(value, int | float) or value < 1:
        raise ToolError(f"{key!r} must be a number from 1 to {MAX_TIMES}")
    return min(round(value), MAX_TIMES)
