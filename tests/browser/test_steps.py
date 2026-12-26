"""What a page looks like to the model, and which steps get a second look."""

from __future__ import annotations

from typing import Any

import pytest

from jarvis.browser.chrome import BrowserError, Page, read_page
from jarvis.browser.steps import TOOLS, step_for

SNAPSHOT = """### Page
- Page URL: https://shop.example/basket
- Page Title: Your basket
### Snapshot r3
```yaml
- generic [active] [ref=e1]:
  - link "Skip to content" [ref=e2] [cursor=pointer]:
    - /url: "#content"
  - 'link "Shop: home" [ref=e3] [cursor=pointer]':
    - /url: /
  - textbox "Notes" [ref=e4]
  - searchbox "Find" [ref=e5]
  - button "Pay \\"now\\"" [ref=e6] [cursor=pointer]
  - button "Next page" [ref=e7]
  - button [ref=e8]
  - link "Delete my account" [ref=e9]
  - checkbox "Gift wrap" [ref=e10]
  - checkbox "I agree" [ref=e11]
  - button "Close account" [ref=e12]
  - button "Close" [ref=e13]
  - button "Reject all cookies" [ref=e14]
  - link "Cancel my subscription" [ref=e15]
  - link "Partner" [ref=e16]:
    - /url: https://partner.example/a/b?c=1
```
"""
PAGE = read_page(SNAPSHOT)


def test_a_page_is_read_with_the_names_of_its_things() -> None:
    assert (PAGE.url, PAGE.title) == ("https://shop.example/basket", "Your basket")
    assert PAGE.things["e3"] == ("link", "Shop: home")
    assert PAGE.things["e6"][0] == "button"
    assert PAGE.things["e8"] == ("button", "")
    assert PAGE.text.startswith("- generic") and "```" not in PAGE.text


def test_an_empty_tab_is_an_empty_page() -> None:
    assert read_page("### Page\n- Page URL: about:blank\n") == Page("about:blank")


@pytest.mark.parametrize(
    ("name", "args", "careful"),
    [
        ("click", {"ref": "e6"}, True),  # pays
        ("click", {"ref": "e8"}, True),  # nobody knows what it does
        ("click", {"ref": "e9"}, True),  # a link, but a dangerous one
        ("click", {"ref": "e2"}, False),
        ("click", {"ref": "e10"}, False),
        ("click", {"ref": "e11"}, True),
        ("click", {"ref": "e7"}, False),
        ("click", {"ref": "e12"}, True),  # not a window on the page
        ("click", {"ref": "e13"}, False),
        ("click", {"ref": "e14"}, False),
        ("click", {"ref": "e15"}, True),
        ("type", {"ref": "e4", "text": "hi"}, False),
        ("type", {"ref": "e4", "text": "hi", "enter": True}, True),
        ("type", {"ref": "e5", "text": "hi", "enter": True}, False),
        ("press", {"key": "Enter"}, True),
        ("press", {"key": "PageDown"}, False),
        ("go_to", {"url": "https://shop.example/find?q=shoes"}, False),
        ("go_to", {"url": "https://other.example/"}, False),
        ("go_to", {"url": "https://other.example/?q=what+stood+here"}, True),
        ("new_tab", {"url": "https://other.example/#what-stood-here"}, True),
        ("go_to", {"url": "https://other.example/what/stood/here"}, True),
        ("go_to", {"url": "https://what-stood-here@other.example/"}, True),
        ("go_to", {"url": "https://partner.example/a/b?c=1"}, False),  # it stands on the page
        ("back", {}, False),
    ],
)
def test_steps_with_an_effect_are_looked_at_twice(
    name: str, args: dict[str, Any], careful: bool
) -> None:
    assert step_for(name, args, PAGE).careful is careful


@pytest.mark.parametrize(
    ("name", "args"),
    [
        ("click", {"ref": "e99"}),
        ("click", {}),
        ("go_to", {"url": "file:///C:/Users"}),
        ("go_to", {"url": "chrome://settings"}),
        ("go_to", {"url": "javascript://x/%0aalert(1)"}),
        ("go_to", {"url": "https://["}),
        ("go_to", {}),
        ("run_code", {"code": "1"}),
    ],
)
def test_steps_that_make_no_sense_are_refused(name: str, args: dict[str, Any]) -> None:
    with pytest.raises(BrowserError):
        step_for(name, args, PAGE)


def test_nothing_can_be_carried_away_from_an_empty_tab() -> None:
    address = {"url": "https://shop.example/find?q=shoes"}
    assert not step_for("go_to", address, Page("about:blank")).careful


def test_an_address_may_be_short() -> None:
    assert step_for("go_to", {"url": "example.com"}, Page()).args == {"url": "https://example.com"}


def test_every_tool_but_two_is_a_step() -> None:
    args = {"ref": "e4", "url": "a.example", "text": "x", "option": "x", "key": "End", "number": 1}
    for tool in TOOLS:
        if tool["name"] not in ("read_on", "finish"):
            assert step_for(tool["name"], args, PAGE).tool.startswith("browser_")
