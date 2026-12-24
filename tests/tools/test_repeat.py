from __future__ import annotations

from pathlib import Path

from fake_pc import FakePc
from jarvis.tools.apps import OpenApp, StartMenu
from jarvis.tools.repeat import WITHIN_S, Repeat
from jarvis.tools.web import OpenLink


def test_only_the_same_thing_a_moment_later_is_a_repeat() -> None:
    now = [100.0]
    repeat = Repeat(lambda: now[0])
    assert not repeat.is_one("a")
    repeat.done("a")
    assert repeat.is_one("a")
    assert not repeat.is_one("b")
    now[0] += WITHIN_S
    assert not repeat.is_one("a")


async def test_a_call_made_twice_opens_one_window(tmp_path: Path) -> None:
    pc = FakePc(tmp_path)
    app = OpenApp(pc, StartMenu(pc), print)
    await app.run({"name": "calculator"})
    assert "already" in (await app.run({"name": "calculator"})).output
    await app.run({"name": "notepad"})
    assert len(pc.did) == 2

    opened = list[str]()
    link = OpenLink(opened.append)
    await link.run({"url": "example.com"})
    assert "already" in (await link.run({"url": "https://example.com/"})).output
    assert opened == ["https://example.com/"]
