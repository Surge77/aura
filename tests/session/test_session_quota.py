"""What the session does once the service has refused for the quota (ADR-0017)."""

from __future__ import annotations

from pathlib import Path

import pytest

from helpers import wait_until
from jarvis.session.events import LinkState
from jarvis.session.ports import Onset, State
from jarvis.session.quota import QuotaMeter
from jarvis.voice.base import AudioOut, OverQuota, ResumptionHandle, Usage
from session_rig import Rig, make_rig


@pytest.fixture(name="rig")
async def refused(rig: Rig) -> Rig:
    rig.fake.emit(OverQuota())
    await wait_until(lambda: rig.session.budget.limited)
    return rig


async def test_nothing_is_held_back_until_the_service_refuses(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    rig.fake.emit(*[Usage(20_000, 300)] * 15)
    await wait_until(lambda: rig.session.budget.meter.used() > 300_000)
    assert await rig.session.ask("one more")
    assert rig.observer.notices == []
    assert len(rig.fake.connects) == 1

    rig.fake.emit(OverQuota())
    await wait_until(lambda: rig.observer.notices != [])
    assert "limit is used up" in rig.observer.notices[-1]
    assert not await rig.session.ask("and another")
    await rig.session.close()


async def test_hot_quota_tightens_compression_and_recycles(rig: Rig) -> None:
    rig.fake.emit(Usage(prompt_tokens=50_000, response_tokens=3_000))  # > 80% of 65k
    await wait_until(lambda: len(rig.fake.connects) == 2)

    assert rig.fake.compression_triggers == [12_000]


async def test_an_exhausted_quota_refuses_the_turn(rig: Rig) -> None:
    rig.fake.emit(Usage(prompt_tokens=40_000, response_tokens=1_000))
    await wait_until(lambda: rig.session.budget.meter.used() > 0)
    rig.session.budget.meter.record(20_000)  # 61k used; the next prompt alone is 40k

    assert not await rig.session.ask("one more")
    assert "ready again in" in rig.observer.notices[-1]
    assert "text" not in rig.fake.sent_kinds()


async def exhaust_quota(rig: Rig) -> None:
    rig.fake.emit(Usage(prompt_tokens=40_000, response_tokens=1_000))
    await wait_until(lambda: rig.session.budget.meter.used() > 0)
    rig.session.budget.meter.record(20_000)


async def test_speech_is_refused_at_the_quota_limit_too(rig: Rig) -> None:
    await exhaust_quota(rig)

    assert rig.session.voice_onset() is Onset.REFUSED
    await rig.session.send_audio(b"\x00\x00")
    await rig.session.end_turn()

    assert rig.session.state is State.IDLE
    assert "ready again in" in rig.observer.notices[-1]
    assert rig.fake.sent_kinds() == []


async def test_the_key_silences_jarvis_even_at_the_quota_limit(rig: Rig) -> None:
    await rig.session.ask("talk")
    rig.fake.emit(AudioOut(b"\x01\x00"))
    await wait_until(lambda: rig.speaker.playing)
    await exhaust_quota(rig)

    assert not rig.session.begin_turn()
    assert not rig.speaker.playing
    assert rig.session.state is State.IDLE


async def test_a_conversation_over_the_limit_starts_again_instead_of_waiting(rig: Rig) -> None:
    rig.fake.emit(ResumptionHandle("h1", resumable=True), Usage(70_000, 0))
    await wait_until(lambda: len(rig.fake.connects) == 2)  # the pressure recycle, resumed
    await wait_until(lambda: rig.session.link.state is LinkState.READY)

    assert not rig.session.begin_turn()
    assert "Starting a new one" in rig.observer.notices[-1]
    await wait_until(lambda: len(rig.fake.connects) == 3)
    assert rig.fake.connects == [None, "h1", None]


async def test_a_second_press_waits_for_the_new_conversation_too(rig: Rig) -> None:
    rig.fake.emit(ResumptionHandle("h1", resumable=True), Usage(70_000, 0))
    await wait_until(lambda: len(rig.fake.connects) == 2)
    await wait_until(lambda: rig.session.link.state is LinkState.READY)

    assert not rig.session.begin_turn()
    assert not rig.session.begin_turn()  # still the old connection, with all its history

    await wait_until(lambda: len(rig.fake.connects) == 3)
    rig.session.budget.meter = QuotaMeter()  # a minute later
    await wait_until(rig.session.begin_turn)


async def test_an_outgrown_conversation_starts_again_from_offline(rig: Rig) -> None:
    rig.fake.emit(ResumptionHandle("h1", resumable=True), Usage(70_000, 0))
    await wait_until(lambda: len(rig.fake.connects) == 2)
    await wait_until(lambda: rig.session.link.state is LinkState.READY)
    rig.fake.fail_connects = 2
    rig.fake.drop_connection()
    await wait_until(lambda: rig.session.link.state is LinkState.OFFLINE)

    assert not rig.session.begin_turn()
    await wait_until(lambda: rig.session.link.state is LinkState.READY)
    assert rig.fake.connects[-1] is None
