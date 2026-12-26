"""Typing for the user, where their cursor is.

What is typed into a terminal and followed by Enter runs, so this is EXECUTE: with the user's key,
which they press for this text in this window.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Mapping
from typing import Any

from jarvis.pc import Pc, PcError, Window
from jarvis.tools.base import Capability, ToolError, ToolResult
from jarvis.tools.repeat import Repeat
from jarvis.tools.window import the_window

MAX_CHARS = 2_000
_OPENING_S = 6.0  # an app that was only just opened has no window yet
_LOOK_S = 0.2
_SETTLE_S = 0.4  # and in a new one the cursor comes a moment later


class TypeText:
    name = "type_text"
    description = (
        "Type a text for the user, where their cursor is. Write out what they mean, with "
        "punctuation, and a list on lines of its own. Name the app if they do."
    )
    capability = Capability.EXECUTE
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "text": {"type": "string"},
            "app": {"type": "string", "description": "Default: the window in front"},
            "enter": {
                "type": "boolean",
                "description": "Also press Enter: only if the user says to send or run it",
            },
        },
        "required": ["text"],
    }

    def __init__(
        self,
        pc: Pc,
        announce: Callable[[str], None],
        opening: Callable[[], tuple[Window | None] | None] = lambda: None,
        *,
        opening_s: float = _OPENING_S,
    ) -> None:
        self._opening = opening  # what was in front before the app that is just opening
        self._pc = pc
        self._announce = announce
        self._opening_s = opening_s
        self._repeat = Repeat()

    @property
    def timeout_s(self) -> float:
        return 60.0

    def snapshot(self, args: Mapping[str, Any]) -> tuple[str, str]:
        """The window is part of it: the user may click elsewhere before they press the key."""
        text, enter = _text(args), args.get("enter") is True
        shown = "\n".join(f"> {line}" for line in text.split("\n"))
        app = args.get("app")
        if app is None and self._opening() is not None:
            where, mark = "the app that has just been opened", ""
        elif app is None:
            window = the_window(self._pc, None)
            where, mark = window.app, str(window.handle)
        else:
            where, mark = str(app), ""
        return f"Type into {where}:\n{shown}{'\nand press Enter' if enter else ''}", mark

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        text, enter = _text(args), args.get("enter") is True
        what = f"{args.get('app')} {enter} {text}"
        if self._repeat.is_one(what):
            return ToolResult("That is typed already.", untrusted=False)
        self._repeat.done(what)
        try:
            app = await asyncio.to_thread(self._type, args.get("app"), text, enter)
        except (PcError, ToolError) as exc:
            self._repeat = Repeat()
            raise ToolError(str(exc)) from exc
        self._repeat.done(what)
        self._announce(f"Typed into {app}")
        return ToolResult(f"It is typed into {app}.", untrusted=False)

    def _type(self, app: object, text: str, enter: bool) -> str:
        window = self._window(app)
        self._pc.write(window, text, enter=enter)
        return window.app

    def _window(self, app: object) -> Window:
        if app is None and (before := self._opening()) is not None:
            return self._new_window(before[0])
        end, waited = time.monotonic() + self._opening_s, False
        while True:
            try:
                window = the_window(self._pc, app)
                break
            except ToolError:
                if app is None or time.monotonic() > end:
                    raise
                waited = True
                time.sleep(_LOOK_S)
        self._pc.to_front(window)
        if waited:
            time.sleep(_SETTLE_S)
        return window

    def _new_window(self, before: Window | None) -> Window:
        """That of the app that is opening. If nothing new comes to the front, it was there."""
        end = time.monotonic() + self._opening_s
        while (window := self._pc.front_window()) in (None, before) and time.monotonic() < end:
            time.sleep(_LOOK_S)
        time.sleep(_SETTLE_S)
        return window or the_window(self._pc, None)


def _text(args: Mapping[str, Any]) -> str:
    text = args.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ToolError("'text' must be what to type")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if len(text) > MAX_CHARS:
        raise ToolError(f"Too long to type: {MAX_CHARS} characters at most.")
    if any(not (c.isprintable() or c == "\n") for c in text):  # a tab or Escape would do things
        text = "".join(c if c.isprintable() or c == "\n" else " " for c in text)
    return text
