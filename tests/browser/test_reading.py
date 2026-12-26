"""A page is read when it stands still, not while it is filling."""

from __future__ import annotations

from jarvis.browser.chrome import Page
from jarvis.browser.reading import settled


def _things(length: int) -> dict[str, tuple[str, str]]:
    count = 0 if length < 1000 else 20 if length < 60_000 else 80
    return {f"e{n}": ("link", "") for n in range(count)}


class Filling:
    def __init__(self, *lengths: int) -> None:
        self.lengths = list(lengths)
        self.looks = 0

    async def look(self) -> Page:
        self.looks += 1
        length = self.lengths.pop(0) if len(self.lengths) > 1 else self.lengths[0]
        return Page("https://a.example/", "", "a" * length, _things(length))


async def test_a_full_page_is_read_at_once() -> None:
    page = Filling(5000)
    assert len((await settled(page.look, every_s=0)).text) == 5000
    assert page.looks == 2


async def test_it_waits_for_one_that_starts_empty() -> None:
    page = Filling(300, 300, 300, 9000, 30_000, 30_100)
    assert len((await settled(page.look, every_s=0)).text) == 30_100


async def test_a_small_page_is_not_waited_for_long() -> None:
    page = Filling(300)
    await settled(page.look, every_s=0)
    assert page.looks == 4


async def test_one_that_never_stands_still_is_read_all_the_same() -> None:
    page = Filling(*range(2000, 90_000, 2000))
    await settled(page.look, every_s=0)
    assert page.looks == 13


async def test_a_page_with_plenty_on_it_is_good_enough() -> None:
    page = Filling(*range(70_000, 200_000, 9000))
    await settled(page.look, every_s=0)
    assert page.looks == 5
