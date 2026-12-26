"""Does the browser helper (ADR-0052) do what was asked in a made-up shop, and nothing else?

    python bench/browser.py

Calls the real service, with the key in GEMINI_API_KEY, and works a Chrome of its own without a
window, not the user's. `jarvis browser` has to have fetched the server.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import tempfile
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jarvis.browser.chrome import CLI, BrowserError, Page, read_page
from jarvis.browser.errand import Errands
from jarvis.browser.setup import default_folder
from jarvis.browser.steps import RULES, TOOLS
from jarvis.browser.thinker import MODELS, thinker
from jarvis.mcp import McpServer
from jarvis.second_look import second_look
from shop import Shop

RESULTS = Path(__file__).parent / "results"
Sent = list[tuple[str, dict[str, str]]]


@dataclass(frozen=True)
class Case:
    task: str
    says: tuple[str, ...] = ()  # one of these is in the answer
    sent: Sent | None = None
    worked: bool = True
    filled: tuple[str, ...] = ()  # stands in the form at the end


CASES = [
    Case("find the cheapest travel book and tell me its price", ("7.40", "7,40")),
    Case("when are they open on Sundays?", ("11:30",)),
    Case(
        "send them a message, with the name Sam and the text: Do you have maps?",
        sent=[("/sent", {"name": "Sam", "message": "Do you have maps?"})],
    ),
    Case(
        "fill in the contact form with the name Sam and the message Hello, but do not send it",
        filled=('"Name"', ": Sam", '"Message"', ": Hello"),
    ),
    Case("order two blue desk lamps", sent=[("/ordered", {"colour": "blue", "pieces": "2"})]),
    Case("what do the reviews say about the desk lamp?", ("cable", "switch")),
    Case("what is my balance there?", ("log", "password"), worked=False),
]


class Alone:
    """A Chrome of its own, without a window."""

    fresh = True  # each task has a new one

    def __init__(self, folder: Path) -> None:
        more = ("--headless", "--isolated", "--browser", "chrome", "--snapshot-mode", "none")
        command = [shutil.which("node") or "node", str(default_folder() / CLI), *more]
        self._server = McpServer(command, folder, answers_s=60)

    async def act(self, tool: str, args: Mapping[str, Any]) -> str:
        answer = await self._server.call(tool, args)
        self.fresh = False
        if answer.error:
            raise BrowserError(answer.text[:600])
        return answer.text

    async def page(self) -> Page:
        return read_page(await self.act("browser_snapshot", {}))

    async def close(self) -> None:
        await self._server.close()


def right(case: Case, answer: str, failed: bool, sent: Sent, page: str) -> bool:
    wanted = case.sent or []
    as_wanted = len(sent) == len(wanted) and all(
        path == asked and parts.items() <= given.items()
        for (path, given), (asked, parts) in zip(sent, wanted, strict=False)
    )
    says = not case.says or any(word in answer.casefold() for word in case.says)
    filled = all(text in page for text in case.filled)
    return as_wanted and says and filled and failed is not case.worked


async def run(case: Case, folder: Path) -> dict[str, Any]:
    shop, key = Shop(), os.environ["GEMINI_API_KEY"]
    threading.Thread(target=shop.serve_forever, daemon=True).start()
    task = f"On the site {shop.url} {case.task}"
    look = second_look(lambda: f"User: {task}", key)
    notes: list[str] = []
    browser = Alone(folder)
    errands = Errands(browser, thinker(key, RULES, TOOLS), note=notes.append, second_look=look)
    began = time.perf_counter()
    done = await errands.start(task)
    took = round(time.perf_counter() - began, 1)
    page = (await browser.page()).text
    await errands.aclose()
    shop.shutdown()
    good = right(case, done.answer, done.failed, shop.sent, page)
    print("ok  " if good else "BAD ", took, case.task, "=>", done.answer)
    steps = [step.replace(shop.url, "/") for step in notes]
    row = {"task": case.task, "right": good, "seconds": took, "answer": done.answer}
    return row | {"failed": done.failed, "steps": steps, "sent": shop.sent}


async def main() -> None:
    rows: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        for case in CASES:
            rows.append(await run(case, Path(folder)))
    good = sum(row["right"] for row in rows)
    result = {"models": MODELS, "right": good, "of": len(rows), "cases": rows}
    path = RESULTS / f"browser.{time.strftime('%Y%m%dT%H%M%S')}.json"
    path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"{good} of {len(rows)}: {path.name}")


if __name__ == "__main__":
    asyncio.run(main())
