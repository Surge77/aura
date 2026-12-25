"""The tabs of a browser, with the browser's own shortcuts (ADR-0040).

Windows only knows the title of the tab in front. To find another one, Jarvis goes through them the
way the user would, and back if it is not there.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Callable, Mapping
from typing import Any

from jarvis.pc import Pc, PcError, Shortcut, Window
from jarvis.tools.base import Capability, ToolError, ToolResult
from jarvis.tools.repeat import Repeat
from jarvis.tools.window import app_named, unclear

BROWSERS = frozenset(
    ("chrome", "msedge", "firefox", "brave", "opera", "vivaldi", "arc", "zen", "chromium")
)
MAX_COUNT = 10
MAX_TABS = 40
_SHOW = "show"
_ACTIONS = (*(str(s) for s in Shortcut), _SHOW)
_DONE = {
    Shortcut.NEW_TAB: "A new tab is open.",
    Shortcut.CLOSE_TAB: "The tab is closed.",
    Shortcut.REOPEN_TAB: "The closed tab is back.",
    Shortcut.NEXT_TAB: "The next tab is in front.",
    Shortcut.PREVIOUS_TAB: "The previous tab is in front.",
}
_CHANGE_S, _LOOK_S = 0.3, 0.02  # a title follows its tab after some 50 ms
_BETWEEN_S = 0.15
_SETTLE_S = 0.2
_WORD = re.compile(r"\w+")
_BETWEEN = re.compile(r"\s+[-\u2013\u2014]\s+")


class Tab:
    name = "tab"
    description = (
        "A tab in the user's browser: close it, open a new or the last closed one, go to the next "
        "or previous, or show one. A website such as YouTube is a tab, not an app. With title it "
        "finds the tab that is called that; without, it is the one in front."
    )
    capability = Capability.CONTROL
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": [*_ACTIONS]},
            "title": {"type": "string", "description": "For close and show, e.g. YouTube"},
            "count": {"type": "integer", "description": "How many tabs, instead of calling again"},
            "browser": {"type": "string", "description": "Only if the user names one"},
        },
        "required": ["action"],
    }

    def __init__(self, pc: Pc, announce: Callable[[str], None], *, pace: float = 1.0) -> None:
        self._pc = pc
        self._announce = announce
        self._pace = pace  # tests do not wait
        self._repeat = Repeat()

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        action, title, count = str(args.get("action")), args.get("title"), args.get("count", 1)
        if action not in _ACTIONS:
            raise ToolError(f"'action' must be one of {', '.join(_ACTIONS)}")
        if title is not None and (not isinstance(title, str) or not _WORD.search(title)):
            raise ToolError("'title' must be words from the title of the tab")
        if isinstance(count, bool) or not isinstance(count, int | float) or count < 1:
            raise ToolError(f"'count' must be a number from 1 to {MAX_COUNT}")
        if title is None and action == _SHOW:
            raise ToolError("Say which tab with 'title'.")
        what = f"{action} {count} {title} {args.get('browser')}"
        if self._repeat.is_one(what):  # the second call would close another tab
            return ToolResult("That is done already.", untrusted=False)
        self._repeat.done(what)
        try:
            done = await asyncio.to_thread(
                self._do, action, title, min(round(count), MAX_COUNT), args.get("browser")
            )
        except (PcError, ToolError) as exc:
            self._repeat = Repeat()
            raise ToolError(str(exc)) from exc
        self._repeat.done(what)
        self._announce(done)
        return ToolResult(done, untrusted=False)

    def _do(self, action: str, title: str | None, count: int, browser: object) -> str:
        windows = self._browsers(browser)
        if title is None:
            self._pc.to_front(windows[0])
            for _ in range(count):
                self._press(windows[0], Shortcut(action))
            return _DONE[Shortcut(action)] if count == 1 else f"Done {count} times."
        if action not in (_SHOW, Shortcut.CLOSE_TAB):
            raise ToolError("'title' is only for close and show.")
        window = next((w for w in windows if self._find(w, title)), None)
        if window is None:
            raise ToolError(f"No tab with {title!r} in its title. Tell the user.")
        if action == _SHOW:
            return "That tab is in front."
        self._press(window, Shortcut.CLOSE_TAB)
        return "That tab is closed."

    def _browsers(self, name: object) -> list[Window]:
        """The browser windows, the one in front first; of one browser, unless several are open and
        none was named."""
        windows = [w for w in self._pc.open_windows() if w.program.casefold() in BROWSERS]
        if not windows:
            raise ToolError("No browser is open.")
        if name is None:
            return windows
        found = app_named(str(name), windows)
        if found.item is None:
            raise ToolError(unclear(f"No window of {name!r} is open.", found))
        return [w for w in windows if w.app == found.item]

    def _find(self, window: Window, title: str) -> bool:
        """Brings the tab to the front of its window, if there is one."""
        self._pc.to_front(window)
        if self._is_there(window, title):
            return True
        seen = [self._pc.title_of(window)]
        while len(seen) < MAX_TABS and not _all_seen(seen):
            seen.append(self._next(window, seen[-1]))
            if self._is_there(window, title):
                return True
        steps = _enough(seen) if _all_seen(seen) else len(seen)
        for _ in range(steps - 1):  # back to where the user was
            self._pc.press(window, Shortcut.PREVIOUS_TAB)
        return False

    def _is_there(self, window: Window, title: str) -> bool:
        """Now, and still a moment later. A busy browser shows a title while the next key is on its
        way to it: closed at once, 3 of 9 tabs were the wrong one."""
        if not _is_called(title, self._pc.title_of(window), window.app):
            return False
        time.sleep(_SETTLE_S * self._pace)
        return _is_called(title, self._pc.title_of(window), window.app)

    def _next(self, window: Window, before: str) -> str:
        """The title of the next tab, which can be the same."""
        self._pc.press(window, Shortcut.NEXT_TAB)
        end = time.monotonic() + _CHANGE_S * self._pace
        while (now := self._pc.title_of(window)) == before and time.monotonic() < end:
            time.sleep(_LOOK_S)
        return now

    def _press(self, window: Window, shortcut: Shortcut) -> None:
        self._pc.press(window, shortcut)
        time.sleep(_BETWEEN_S * self._pace)


def _all_seen(titles: list[str]) -> bool:
    """The first ones again: Jarvis has been round, and is at the last of them."""
    first = _enough(titles)
    return len(titles) > first and titles[-first:] == titles[:first]


def _enough(titles: list[str]) -> int:
    """How many titles in a row are not there twice by chance. Three empty tabs are."""
    return 3 if len(set(titles[:3])) > 1 else 10


def _is_called(said: str, title: str, app: str) -> bool:
    """All words of `said` are in the title. The name of the browser at its end does not count."""
    parts = _BETWEEN.split(title)
    if len(parts) > 1 and _words(parts[-1]) & _words(app):
        parts.pop()
    words = _words(" ".join(parts))
    return _words(said) <= words or "".join(_WORD.findall(said.casefold())) in words


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.casefold()))
