"""The user's Chrome, through Microsoft's Playwright MCP server and its extension.

The extension puts the tabs Jarvis works in into a group of their own, and shows it the logins the
user has. The server runs only while there is something to do.
"""

from __future__ import annotations

import asyncio
import re
import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jarvis.mcp import McpError, McpServer
from jarvis.pc import PcError

TOKEN = "PLAYWRIGHT_MCP_EXTENSION_TOKEN"  # noqa: S105 - the name of the variable
CLI = Path("node_modules") / "@playwright" / "mcp" / "cli.js"
_ANSWERS_S = 75.0  # a page may take a minute to load
_URL = re.compile(r"^- Page URL: (.*)$", re.MULTILINE)
_TITLE = re.compile(r"^- Page Title: (.*)$", re.MULTILINE)
_THING = re.compile(r"^\s*- '?([a-z]+)(?: (\"(?:[^\"\\]|\\.)*\"))?.*?\[ref=(\w+)\]", re.MULTILINE)
_YAML = re.compile(r"```yaml\n(.*?)\n?```", re.DOTALL)


class BrowserError(Exception):
    """It did not work. The message is for the model or the user."""


@dataclass(frozen=True)
class Page:
    url: str = ""
    title: str = ""
    text: str = ""  # everything on it, each thing with its ref
    things: Mapping[str, tuple[str, str]] = field(default_factory=dict[str, tuple[str, str]])


def read_page(answer: str) -> Page:
    url, title, text = _URL.search(answer), _TITLE.search(answer), _YAML.search(answer)
    shown = text[1] if text else ""
    things = {ref: (kind, name.strip('"')) for kind, name, ref in _THING.findall(shown)}
    return Page(url[1].strip() if url else "", title[1].strip() if title else "", shown, things)


class Chrome:
    def __init__(self, folder: Path, token: str, open_chrome: Callable[[], None]) -> None:
        node = shutil.which("node") or "node"
        more = ("--extension", "--snapshot-mode", "none", "--codegen", "none")
        ours = ("--session-name", "Jarvis", "--output-dir", str(folder / "output"))
        command = [node, str(folder / CLI), *more, *ours]
        self._output = folder / "output"
        self._open_chrome = open_chrome
        self._connected = False
        self._server = McpServer(command, folder, answers_s=_ANSWERS_S, env={TOKEN: token})

    @property
    def fresh(self) -> bool:
        """The next page will be an empty tab."""
        return not self._connected

    async def act(self, tool: str, args: Mapping[str, Any]) -> str:
        """What the browser says. BrowserError if it did not work."""
        try:
            if not self._connected:  # a Chrome that the server had to start would end with it
                await asyncio.to_thread(self._open_chrome)
            answer = await self._server.call(tool, args)
        except (McpError, PcError, OSError) as exc:
            self._connected = False
            raise BrowserError(f"The browser does not answer: {exc}") from exc
        if answer.error:
            raise BrowserError(answer.text[:600])
        self._connected = True
        return answer.text

    async def page(self) -> Page:
        return read_page(await self.act("browser_snapshot", {}))

    async def close(self) -> None:
        """The tabs stay open: the user may want to go on in them."""
        self._connected = False
        await self._server.close()
        await asyncio.to_thread(shutil.rmtree, self._output, ignore_errors=True)
