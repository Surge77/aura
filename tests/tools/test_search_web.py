from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from gate_rig import LATER, make
from helpers import ScriptedTool
from jarvis.online import OnlineError
from jarvis.tools.base import ToolError
from jarvis.tools.search_web import MAX_QUERY_CHARS, SearchWeb

NOW = datetime(2026, 12, 26, 9, 0, tzinfo=UTC)
PYTHON = {
    "title": "Python  3.15.2\nreleased",
    "url": "https://www.python.org/downloads/",
    "content": "The newest\n\nversion is 3.15.2.",
    "published_date": "Tue, 08 Dec 2026 17:00:00 GMT",
}


class Tavily:
    def __init__(self, *results: Any, error: OnlineError | None = None) -> None:
        self.answer: Any = {"results": list(results)}
        self.error = error
        self.asked: list[tuple[Mapping[str, Any], Mapping[str, str]]] = []

    def __call__(
        self, url: str, body: Mapping[str, Any] | None = None, headers: Mapping[str, str] = {}
    ) -> Any:
        assert url == "https://api.tavily.com/search" and body is not None
        self.asked.append((body, headers))
        if self.error is not None:
            raise self.error
        return self.answer


def searching(tavily: Tavily, key: str | None = None) -> tuple[SearchWeb, list[str], list[float]]:
    told, clock = list[str](), [100.0]
    tool = SearchWeb(told.append, key, fetch=tavily, now=lambda: NOW, clock=lambda: clock[0])
    return tool, told, clock


async def test_what_the_model_gets() -> None:
    tavily = Tavily(PYTHON, {"title": "No text", "url": "https://a.b", "content": " "}, "junk")
    tool, told, _ = searching(tavily)
    result = await tool.run({"query": " latest  Python "})
    assert result.untrusted
    assert result.output == (
        "Found on the web on Saturday, 26 December 2026:\n\n"
        "Python 3.15.2 released (python.org, 8 December 2026)\n"
        "https://www.python.org/downloads/\n"
        "The newest version is 3.15.2."
    )
    assert told == ["Searching the web for: latest Python"]
    ((body, headers),) = tavily.asked
    assert (body["query"], body["topic"]) == ("latest Python", "general")
    assert headers == {"X-Tavily-Access-Mode": "keyless"}


async def test_the_users_key_is_used_and_never_shown() -> None:
    tavily = Tavily()
    tool, told, _ = searching(tavily, "tvly-secret")
    result = await tool.run({"query": "cricket", "news": True})
    assert tavily.asked[0][1] == {"Authorization": "Bearer tvly-secret"}
    assert tavily.asked[0][0]["topic"] == "news"
    assert result.output == "Nothing found on the web for: cricket"
    assert "secret" not in f"{told}{result}{tool.preview({'query': 'cricket'})}"


async def test_the_same_question_is_searched_once_a_minute() -> None:
    tavily = Tavily(PYTHON)
    tool, _, clock = searching(tavily)
    first = await tool.run({"query": "python"})
    assert await tool.run({"query": "python"}) is first
    await tool.run({"query": "python", "news": True})
    clock[0] += 61
    await tool.run({"query": "python", "news": True})
    assert len(tavily.asked) == 3


@pytest.mark.parametrize(
    "query", [None, "", " ", 7, "x" * (MAX_QUERY_CHARS + 1), "what is AIza" + "x" * 35]
)
async def test_what_is_not_sent(query: object) -> None:
    tavily = Tavily()
    tool, told, _ = searching(tavily)
    with pytest.raises(ToolError):
        tool.preview({"query": query})
    with pytest.raises(ToolError):
        await tool.run({"query": query})
    assert tavily.asked == [] and told == []


@pytest.mark.parametrize(
    ("status", "key", "says"),
    [
        (429, None, "app.tavily.com"),
        (429, "k", "Too many searches"),
        (401, "k", "does not accept"),
        (432, "k", "used up"),
        (None, "k", "Is the PC online"),
    ],
)
async def test_why_it_failed(status: int | None, key: str | None, says: str) -> None:
    error = OnlineError("Cannot be reached. Is the PC online?", status)
    tool, told, _ = searching(Tavily(error=error), key)
    with pytest.raises(ToolError, match=says):
        await tool.run({"query": "python"})
    assert len(told) == (2 if key is None else 1)  # where to get a key, to read


@pytest.mark.parametrize("answer", [None, [], {}, {"results": "x"}])
async def test_an_unreadable_answer(answer: Any) -> None:
    tavily = Tavily()
    tavily.answer = answer
    with pytest.raises(ToolError, match="unreadable"):
        await searching(tavily)[0].run({"query": "python"})


async def test_after_a_file_it_needs_the_key(tmp_path: Path) -> None:
    """What a file said could be in the words."""
    tavily = Tavily(PYTHON)
    desk = make(tmp_path, searching(tavily)[0], ScriptedTool("read"))
    desk.call("a", "search_web", query="python")
    await desk.result("a")
    assert desk.card.requests == []  # it came from the user

    desk.call("b", "search_web", query="cricket")  # and this maybe from the page
    await desk.shown()
    assert desk.card.requests[0].shown == "Search the web, with Tavily, for:\ncricket"
    assert len(tavily.asked) == 1
    desk.gate.press(approve=True, at=LATER)
    await desk.result("b")
    assert len(tavily.asked) == 2
