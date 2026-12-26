"""A task in the browser from start to end, with a scripted model and a made-up browser."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping, Sequence
from typing import Any, cast

from jarvis.audit import AuditError
from jarvis.browser import errand as errand_module
from jarvis.browser.chrome import BrowserError, Page
from jarvis.browser.errand import PART, Errands
from jarvis.online import OnlineError

SHOP = Page("https://shop.example/", "Shop", "the shop", {"e1": ("button", "Pay")})


class FakeBrowser:
    def __init__(self, page: Page = SHOP) -> None:
        self.now = page
        self.done: list[tuple[str, Mapping[str, Any]]] = []
        self.problem: Exception | None = None
        self.closed = 0

    async def act(self, tool: str, args: Mapping[str, Any]) -> str:
        if self.problem is not None:
            raise self.problem
        self.done.append((tool, args))
        return ""

    async def page(self) -> Page:
        return self.now

    async def close(self) -> None:
        self.closed += 1


class Model:
    """Says what it is told to, and keeps what it was shown."""

    def __init__(self, *steps: Any) -> None:
        self.steps = list(steps)
        self.shown: list[str] = []

    async def __call__(self, talk: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        self.shown.append(json.dumps(talk))
        step = self.steps.pop(0) if len(self.steps) > 1 else self.steps[0]
        if isinstance(step, Exception):
            raise step
        if step == "hang":
            await asyncio.sleep(60)
        return {
            "role": "model",
            "parts": [
                {"functionCall": {"name": name, "args": args}} for name, args in _calls(step)
            ],
        }


FINISH = ("finish", {"answer": "It costs 5.", "worked": True})
CLICK = "Click the button 'Pay'"
PAY = ("click", {"ref": "e1"})


def errands(browser: FakeBrowser, model: Model, notes: list[str], look: Any = None) -> Errands:
    return Errands(browser, model, note=notes.append, second_look=look, settles_s=0)


def _calls(step: Any) -> list[Any]:
    return cast("list[Any]", step) if isinstance(step, list) else [step]


async def test_it_works_until_the_model_is_done() -> None:
    browser, notes = FakeBrowser(), list[str]()
    model = Model(("go_to", {"url": "https://shop.example/a"}), PAY, FINISH)
    work = errands(browser, model, notes)
    done = await work.start("What does it cost?")
    assert (done.answer, done.failed, work.busy) == ("It costs 5.", False, False)
    assert [tool for tool, _ in browser.done] == ["browser_navigate", "browser_click"]
    assert notes == done.steps == ["Open https://shop.example/a", "Click the button 'Pay'"]
    assert "What does it cost?" in model.shown[-1]
    assert model.shown[-1].count("the shop") == 1  # only the page as it is now
    await work.aclose()
    assert browser.closed == 1


async def test_the_second_look_can_stop_a_step() -> None:
    async def look(action: str) -> str | None:
        assert "Buy nothing" in action and "'Pay'" in action
        return "they said to buy nothing"

    browser, notes, model = FakeBrowser(), list[str](), Model(PAY, FINISH)
    await errands(browser, model, notes, look).start("Buy nothing")
    assert browser.done == []
    assert notes == [f"Stopped by the second look: {CLICK} (they said to buy nothing)"]
    assert "did not ask for this" in model.shown[-1]


async def test_it_goes_on_if_nobody_can_look() -> None:
    async def look(_: str) -> str | None:
        raise OnlineError("busy", 503)

    browser, notes = FakeBrowser(), list[str]()
    await errands(browser, Model(PAY, FINISH), notes, look).start("Pay")
    assert len(browser.done) == 1 and notes[0].startswith("No second look")


async def test_what_cannot_be_logged_is_not_done() -> None:
    def note(_: str) -> None:
        raise AuditError("The disk is full.")

    browser = FakeBrowser()
    done = await Errands(browser, Model(PAY), note=note, settles_s=0).start("Pay")
    assert browser.done == [] and done.failed and done.answer == "The disk is full."


async def test_the_model_hears_what_went_wrong_and_tries_something_else() -> None:
    browser, model = FakeBrowser(), Model(("click", {"ref": "e7"}), FINISH)
    done = await errands(browser, model, []).start("Look")
    assert "There is no 'e7'" in model.shown[-1] and not done.failed


async def test_only_the_first_of_several_steps_is_done() -> None:
    browser, model = FakeBrowser(), Model([PAY, PAY], FINISH)
    await errands(browser, model, []).start("Pay")
    assert len(browser.done) == 1 and "one step at a time" in model.shown[-1]


async def test_a_long_page_is_read_in_parts() -> None:
    page = Page("https://a.example/", "Long", "a" * PART + "the end of it")
    model = Model(("read_on", {}), FINISH)
    await errands(FakeBrowser(page), model, []).start("Read")
    assert "the end of it" not in model.shown[0] and "the end of it" in model.shown[1]


async def test_secrets_on_a_page_are_not_sent() -> None:
    key = "AKIA" + "IOSFODNN7EXAMPLE"
    model = Model(FINISH)
    await errands(FakeBrowser(Page("https://a.example/", "Keys", key)), model, []).start("Read")
    assert key not in model.shown[0]


async def test_the_next_task_knows_the_last_one() -> None:
    model = Model(FINISH)
    work = errands(FakeBrowser(), model, [])
    await work.start("Find shoes")
    await work.start("Now in blue")
    assert "Find shoes" in model.shown[1] and "It costs 5." in model.shown[1]


async def test_it_can_be_stopped() -> None:
    work = errands(FakeBrowser(), Model("hang"), [])
    running = work.start("Something long")
    await asyncio.sleep(0)
    assert work.busy and await work.stop()
    assert running.result().failed and not work.busy
    assert not await work.stop()


async def test_it_does_not_go_on_for_ever(monkeypatch: Any) -> None:
    done = await errands(FakeBrowser(), Model(("back", {})), []).start("Go in circles")
    assert done.failed and "40 steps" in done.answer
    monkeypatch.setattr(errand_module, "LONGEST_S", 0.05)
    done = await errands(FakeBrowser(), Model("hang"), []).start("Sleep")
    assert done.failed and "too long" in done.answer


async def test_problems_end_it_with_a_word() -> None:
    for problem in (BrowserError("No Chrome."), OnlineError("No model."), ValueError("?")):
        done = await errands(FakeBrowser(), Model(problem), []).start("Look")
        assert done.failed and done.answer


async def test_the_server_ends_when_nothing_is_to_do(monkeypatch: Any) -> None:
    monkeypatch.setattr(errand_module, "IDLE_S", 0.01)
    browser = FakeBrowser()
    await errands(browser, Model(FINISH), []).start("Look")
    await asyncio.sleep(0.1)
    assert browser.closed == 1
