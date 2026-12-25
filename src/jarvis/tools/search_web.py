"""Searching the web with Tavily.

The words searched for leave the machine, so the user sees them each time, and after untrusted data
they need the key: they might hold what a file said. They go to one service, not to an address a
file could name. Works without a key of Tavily's, but then only now and then (ADR-0043).
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Callable, Mapping
from datetime import datetime
from email.utils import parsedate_to_datetime
from typing import Any, cast
from urllib.parse import urlsplit

from jarvis.online import Fetch, OnlineError, fetch
from jarvis.redact import redact
from jarvis.timers import local_now
from jarvis.tools.base import Capability, ToolError, ToolResult

URL = "https://api.tavily.com/search"
MAX_QUERY_CHARS = 300
MAX_RESULTS = 5
_MAX_TEXT = 900  # characters of one result
_SAME_S = 60.0
_GET_A_KEY = (
    "A free key from app.tavily.com, saved as TAVILY_API_KEY, allows 1,000 searches a month."
)
_SPACE = re.compile(r"\s+")


class SearchWeb:
    name = "search_web"
    description = (
        "Search the web, for what is new or may have changed: news, prices, results, versions, "
        "opening hours. Returns passages of a few pages with their addresses."
    )
    capability = Capability.LOOKUP
    parameters: Mapping[str, Any] = {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "As typed into a search engine"},
            "news": {"type": "boolean", "description": "True for what happened in the last days"},
        },
        "required": ["query"],
    }

    def __init__(
        self,
        announce: Callable[[str], None],
        key: str | None = None,
        *,
        fetch: Fetch = fetch,
        now: Callable[[], datetime] = local_now,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._announce = announce
        self._key = key
        self._fetch = fetch
        self._now = now
        self._clock = clock
        self._last: tuple[tuple[str, bool], float, ToolResult] | None = None

    def preview(self, args: Mapping[str, Any]) -> str:
        return f"Search the web, with Tavily, for:\n{_query(args)}"

    async def run(self, args: Mapping[str, Any]) -> ToolResult:
        query, news = _query(args), args.get("news") is True
        if self._last is not None:
            asked, at, result = self._last
            if asked == (query, news) and self._clock() - at < _SAME_S:
                return result  # asked twice for one question: every search counts
        self._announce(f"Searching the web for: {query}")
        body = {
            "query": query,
            "topic": "news" if news else "general",
            "search_depth": "fast",
            "chunks_per_source": 2,
            "max_results": MAX_RESULTS,
            "include_published_date": True,
        }
        access = (
            {"Authorization": f"Bearer {self._key}"}
            if self._key
            else {"X-Tavily-Access-Mode": "keyless"}
        )
        try:
            answer = await asyncio.to_thread(self._fetch, URL, body, access)
        except OnlineError as exc:
            raise ToolError(self._why(exc)) from exc
        result = ToolResult(_told(query, answer, self._now()))
        self._last = ((query, news), self._clock(), result)
        return result

    def _why(self, exc: OnlineError) -> str:
        if exc.status == 401:
            return "Tavily does not accept the key in TAVILY_API_KEY."
        if exc.status == 429 and self._key is None:
            self._announce(f"Too many searches without a key. {_GET_A_KEY}")
            return (
                "Without a key of the user's, Tavily allows a search only now and then: the next "
                f"question may work again. {_GET_A_KEY}"
            )
        if exc.status == 429:
            return "Too many searches in a minute. Try again in one."
        if exc.status in (432, 433):
            return "The searches of this month are used up."
        return str(exc)


def _query(args: Mapping[str, Any]) -> str:
    query = args.get("query")
    query = _SPACE.sub(" ", query).strip() if isinstance(query, str) else ""
    if not query:
        raise ToolError("'query' must say what to search for")
    if len(query) > MAX_QUERY_CHARS:
        raise ToolError(f"Search for a few words, not more than {MAX_QUERY_CHARS} characters.")
    if redact(query).found:
        raise ToolError("That contains something like a password or a key, and is not sent.")
    return query


def _told(query: str, answer: Any, now: datetime) -> str:
    found = cast("dict[str, Any]", answer).get("results") if isinstance(answer, dict) else None
    if not isinstance(found, list):
        raise ToolError("Tavily sent something unreadable.")
    pages = [_page(page) for page in cast("list[Any]", found)[:MAX_RESULTS]]
    pages = [page for page in pages if page]
    if not pages:
        return f"Nothing found on the web for: {query}"
    return f"Found on the web on {now:%A}, {now.day} {now:%B %Y}:\n\n" + "\n\n".join(pages)


def _page(page: Any) -> str:
    """'' if it is not one."""
    try:
        title, url, text = (str(page[name]) for name in ("title", "url", "content"))
        host = urlsplit(url).hostname
    except (KeyError, TypeError, ValueError):
        return ""
    if not host or not text.strip():
        return ""
    when = _day(page.get("published_date"))
    text = _SPACE.sub(" ", text).strip()
    text = text if len(text) <= _MAX_TEXT else f"{text[:_MAX_TEXT]}..."
    head = f"{_SPACE.sub(' ', title)[:150]} ({host.removeprefix('www.')}{when})"
    return "\n".join([head, *([url] if len(url) <= 300 else []), text])


def _day(published: Any) -> str:
    if not isinstance(published, str):
        return ""
    for read in (parsedate_to_datetime, datetime.fromisoformat):
        try:
            day = read(published)
        except (ValueError, TypeError):
            continue
        return f", {day.day} {day:%B %Y}"
    return ""
