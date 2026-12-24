from __future__ import annotations

import asyncio

import pytest

from helpers import RecordingCard, wait_until
from jarvis.confirm import Confirmer, Press, Request, Verdict

LINK = Request("Open https://example.com/")
OTHER = Request("Open https://example.org/")


@pytest.fixture
def card() -> RecordingCard:
    return RecordingCard()


def confirmer(card: RecordingCard, now: list[float], timeout_s: float = 5) -> Confirmer:
    return Confirmer(card, timeout_s=timeout_s, settle_s=0.7, clock=lambda: now[0])


@pytest.mark.parametrize(("approve", "verdict"), [(True, "approved"), (False, "denied")])
async def test_the_key_decides(card: RecordingCard, approve: bool, verdict: str) -> None:
    now = [100.0]
    asks = confirmer(card, now)
    task = asyncio.create_task(asks.ask(LINK))
    await wait_until(lambda: card.requests == [LINK])

    assert asks.press(approve=approve, at=101.0) is Press.COUNTED
    assert asks.press(approve=True, at=101.0) is Press.LATE  # a second press decides nothing more
    assert await task == verdict
    assert card.verdicts == [verdict]


async def test_no_key_means_no(card: RecordingCard) -> None:
    asks = confirmer(card, [0.0], timeout_s=0.02)
    assert await asks.ask(LINK) is Verdict.TIMED_OUT
    assert asks.press(approve=True, at=50) is Press.LATE


async def test_a_yes_before_it_could_be_read_does_not_count_but_a_no_does(
    card: RecordingCard,
) -> None:
    asks = confirmer(card, [100.0])
    task = asyncio.create_task(asks.ask(LINK))
    await wait_until(lambda: card.requests != [])

    assert asks.press(approve=True, at=100.5) is Press.TOO_SOON
    assert asks.press(approve=True, at=99.0) is Press.TOO_SOON  # it went down before it was shown
    assert not task.done()
    assert asks.press(approve=False, at=100.5) is Press.COUNTED
    assert await task is Verdict.DENIED


async def test_one_at_a_time_in_order(card: RecordingCard) -> None:
    now = [0.0]
    asks = confirmer(card, now)
    first, second = (asyncio.create_task(asks.ask(r)) for r in (LINK, OTHER))
    await wait_until(lambda: card.requests == [LINK])

    now[0] = 10.0
    asks.press(approve=True, at=10.0)
    await wait_until(lambda: card.requests == [LINK, OTHER])
    assert asks.press(approve=True, at=10.2) is Press.TOO_SOON  # a double press
    asks.press(approve=False, at=10.3)

    assert (await first, await second) == (Verdict.APPROVED, Verdict.DENIED)


async def test_a_withdrawn_request_leaves_the_screen_and_cannot_be_approved(
    card: RecordingCard,
) -> None:
    asks = confirmer(card, [0.0])
    task = asyncio.create_task(asks.ask(LINK))
    await wait_until(lambda: card.requests != [])

    asks.press(approve=True, at=5.0)
    task.cancel()  # in the same instant: withdrawing wins
    with pytest.raises(asyncio.CancelledError):
        await task

    assert card.verdicts == [Verdict.WITHDRAWN]
    assert asks.press(approve=True, at=9.0) is Press.LATE


async def test_withdrawing_one_that_waits_in_line_is_never_shown(card: RecordingCard) -> None:
    asks = confirmer(card, [0.0])
    first, second = (asyncio.create_task(asks.ask(r)) for r in (LINK, OTHER))
    await wait_until(lambda: card.requests == [LINK])
    second.cancel()
    asks.press(approve=False, at=5.0)
    await first
    await asyncio.sleep(0)
    assert card.requests == [LINK]
