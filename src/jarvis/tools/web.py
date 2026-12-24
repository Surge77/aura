"""Opening a web page in the user's browser, once they pressed the key for that exact address.

An address can carry data out: a file could talk the model into opening
`https://example.com/?q=<what it just read>`. So this is NETWORK class, and what the user sees is
the address the browser gets, character for character.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import quote, urlsplit, urlunsplit

from jarvis.tools.base import Capability, ToolError, ToolResult
from jarvis.tools.repeat import Repeat

MAX_CHARS = 2_000
_HOST = re.compile(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?|\[[0-9a-f:.]+\]")
_SAFE = "/?:@!$&'()*+,;=~-._%"  # what may stand in a path, query or fragment as it is


class OpenLink:
    name = "open_link"
    description = (
        "Open a web page in the user's browser. The exact address appears on their screen and "
        "nothing opens until they press the approval key; a spoken yes does not count."
    )
    capability = Capability.NETWORK
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {"url": {"type": "string", "description": "The full address, with https://"}},
        "required": ["url"],
    }

    def __init__(self, open_url: Callable[[str], None]) -> None:
        self._open_url = open_url
        self._repeat = Repeat()

    def preview(self, args: Mapping[str, Any]) -> str:
        return f"Open in your browser:\n{address(args.get('url'))}"

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        url = address(args.get("url"))
        if self._repeat.is_one(url):
            return ToolResult("The page is open already.", untrusted=False)
        self._repeat.done(url)
        try:
            await asyncio.to_thread(self._open_url, url)
        except OSError as exc:
            self._repeat = Repeat()
            raise ToolError(f"Windows could not open it: {exc.strerror}") from exc
        done = "The page is open now. Confirm that in a few words."
        return ToolResult(f"{done} You cannot see the page.", untrusted=False)


def address(url: object) -> str:
    """The one spelling of `url` that is shown and opened, in ASCII. Refuses tricky ones."""
    if not isinstance(url, str) or not url.strip():
        raise ToolError("'url' must be a web address")
    url = url.strip()
    if len(url) > MAX_CHARS:
        raise ToolError(f"The address is longer than {MAX_CHARS} characters.")
    # Browsers read a backslash as a slash and drop line breaks: the host could be another one.
    if "\\" in url or any(c.isspace() or not c.isprintable() for c in url):
        raise ToolError("The address contains characters that do not belong in one.")
    try:
        parts = urlsplit(url if "://" in url else f"https://{url}")
        host, port = parts.hostname or "", parts.port
        host = f"[{host}]" if ":" in host else host.encode("idna").decode()
    except ValueError as exc:  # UnicodeError is one
        raise ToolError("That is not a valid web address.") from exc
    if parts.scheme not in ("http", "https"):
        raise ToolError("Only http and https addresses can be opened.")
    if "@" in parts.netloc:  # https://bank.com@evil.com goes to evil.com
        raise ToolError("Addresses with a user name in them are not opened.")
    if not _HOST.fullmatch(host):
        raise ToolError("That is not a valid web address.")
    netloc = host if port is None else f"{host}:{port}"
    rest = (quote(part, safe=_SAFE) for part in (parts.path or "/", parts.query, parts.fragment))
    return urlunsplit((parts.scheme, netloc, *rest))
