"""Starting a conversation with "Jarvis" instead of the key (ADR-0037)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from conversation_rig import QUIET, SPEECH, LoudnessModel, Rig, open_rig, settle
from helpers import wait_until
from jarvis import conversation
from jarvis.audio.standby import Standby
from jarvis.conversation import IDLE_CLOSE_S, WOKEN_CLOSE_S
from jarvis.session.ports import State
from jarvis.session.second_try import CALLED


class Word:
    """Takes any 300 ms of speech for its name."""

    def __init__(self) -> None:
        self.speech = 0

    def hear(self, pcm: bytes) -> bool:
        self.speech += pcm.count(SPEECH)
        return self.speech >= 30

    def reset(self) -> None:
        self.speech = 0


@pytest.fixture
async def rig(tmp_path: Path) -> AsyncIterator[Rig]:
    async with open_rig(tmp_path, Standby(Word(), LoudnessModel())) as rig:
        await settle()
        yield rig


async def test_nothing_is_sent_before_the_words(rig: Rig) -> None:
    before = rig.fake.sent_kinds()
    assert rig.streams.waiting
    assert not rig.streams.live
    await rig.hear(QUIET, 3)
    await rig.hear(SPEECH, 0.2)
    await rig.hear(QUIET, 3)
    assert rig.fake.sent_kinds() == before
    assert rig.session.state is State.IDLE


async def test_a_locked_pc_listens_to_nobody(tmp_path: Path) -> None:
    """Whoever stands in front of the lock screen could else open files and pages."""
    locked = [True]
    async with open_rig(tmp_path, Standby(Word(), LoudnessModel()), lambda: locked[0]) as rig:
        await settle()
        await rig.hear(QUIET, 2)
        await rig.hear(SPEECH, 1.0)
        assert not rig.streams.live
        locked[0] = False
        await rig.hear(QUIET, 2)
        await rig.hear(SPEECH, 1.0)
        assert rig.streams.live
        locked[0] = True  # in the middle of a conversation
        await rig.hear(SPEECH, 1.5)
        assert not rig.streams.live
        assert rig.streams.waiting


async def test_the_words_open_a_conversation_and_go_with_what_follows(rig: Rig) -> None:
    await rig.hear(QUIET, 2)
    await rig.hear(SPEECH, 1.0)  # the name, and a question in the same breath
    assert rig.streams.live
    await rig.hear(QUIET, 0.5)
    assert rig.session.state is State.THINKING
    kinds = rig.fake.sent_kinds()
    assert kinds[-1] == "end_turn"
    sent = kinds.count("audio") * 0.032
    assert 1.0 <= sent <= 1.9  # all of it, and little around it

    await rig.answer()
    assert rig.session.state is State.SPEAKING


async def test_the_name_alone_is_a_turn_too(rig: Rig) -> None:
    """It was over before the conversation began, so it has to be handed on."""
    await rig.hear(QUIET, 2)
    await rig.hear(SPEECH, 0.32)
    assert rig.streams.live
    await rig.hear(QUIET, 1.1)
    assert rig.fake.sent_kinds()[-1] == "end_turn"
    await wait_until(lambda: rig.fake.sent_kinds()[-1] == "turn", within_s=3)  # nothing came back
    assert rig.fake.sent[-1].payload[1] == CALLED


async def test_a_pause_after_the_name_does_not_cost_the_question(rig: Rig) -> None:
    """ "Hey Jarvis ... what time is it?" is one turn, and ends as soon as any other."""
    await rig.hear(QUIET, 2)
    await rig.hear(SPEECH, 0.32)
    await rig.hear(QUIET, 0.8)
    assert "end_turn" not in rig.fake.sent_kinds()
    await rig.hear(SPEECH, 0.6)
    await rig.hear(QUIET, 0.45)
    assert rig.fake.sent_kinds().count("end_turn") == 1

    await rig.answer()
    rig.playback.flush()
    rig.session.hush()
    await rig.hear(SPEECH, 0.32)
    await rig.hear(QUIET, 0.45)  # only the first turn is given more time
    assert rig.fake.sent_kinds().count("end_turn") == 2


async def test_a_backlog_does_not_cost_the_end_of_the_question(rig: Rig) -> None:
    """The loop was busy: the queue is nearly full, and what was kept before it comes on top."""
    await rig.hear(QUIET, 2)
    before = rig.fake.sent_kinds().count("audio")
    for frame, seconds in ((SPEECH, 0.32), (QUIET, 0.1), (SPEECH, 4.4)):
        for _ in range(round(seconds * 100)):
            rig.streams.on_frame(frame)
    await settle()
    sent = (rig.fake.sent_kinds().count("audio") - before) * 0.032
    assert sent > 4.6
    assert rig.conversation.dropped_frames == 0


async def test_it_closes_sooner_and_then_waits_again(rig: Rig) -> None:
    await rig.hear(SPEECH, 0.4)
    await rig.hear(QUIET, 1.1)
    rig.session.hush()
    await rig.hear(QUIET, WOKEN_CLOSE_S + 0.5)
    assert rig.streams.waiting
    assert not rig.streams.live

    await rig.press()  # by key it is as patient as ever
    await rig.hear(QUIET, WOKEN_CLOSE_S + 0.5)
    assert rig.streams.live
    await rig.hear(QUIET, IDLE_CLOSE_S - WOKEN_CLOSE_S)
    assert rig.streams.waiting

    await rig.hear(SPEECH, 0.4)
    assert rig.streams.live


async def test_the_key_still_opens_and_closes(rig: Rig) -> None:
    await rig.press()
    assert rig.streams.live
    await rig.press()
    assert rig.streams.waiting


async def test_the_echo_canceller_starts_over_each_time(rig: Rig) -> None:
    await rig.press()
    await rig.press()
    assert rig.cleaner.starts == 1
    await rig.hear(SPEECH, 0.4)
    assert rig.cleaner.starts == 2


async def test_a_lost_microphone_gives_way_to_another(rig: Rig) -> None:
    rig.streams.on_lost()
    await settle()
    assert rig.streams.waiting
    assert "went away" in rig.observer.notices[-1]


async def test_without_any_microphone_it_goes_on_looking(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(conversation, "LOOK_S", 0.02)
    rig.streams.error = "There is no microphone."
    rig.streams.close()
    rig.streams.on_lost()
    await wait_until(lambda: not rig.conversation.by_voice)
    await asyncio.sleep(0.1)
    assert len([told for told in rig.observer.notices if "is off until that works" in told]) == 1

    rig.streams.error = None  # plugged in again
    await wait_until(lambda: rig.conversation.by_voice)
    assert rig.streams.waiting
    assert "works again" in rig.observer.notices[-1]
    monkeypatch.setattr(conversation, "LOOK_S", 3.0)
    await rig.hear(QUIET, 0.1)
    await rig.hear(SPEECH, 0.4)
    assert rig.streams.live


async def test_a_microphone_that_sends_nothing_is_lost(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    lost: list[bool] = []
    monkeypatch.setattr(rig.streams, "lost", lambda: lost.append(True))
    monkeypatch.setattr(conversation, "LOOK_S", 0.02)
    await rig.hear(QUIET, 0.01)
    await wait_until(lambda: bool(lost))


async def test_headphones_are_used_when_they_are_connected(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig.streams.stale = True
    listened: list[bool] = []
    listen = rig.streams.listen

    def counted() -> None:
        listened.append(True)
        listen()

    monkeypatch.setattr(rig.streams, "listen", counted)
    await rig.hear(QUIET, 0.1)
    before = len(listened)
    await rig.hear(QUIET, 1.0)  # not at every frame
    assert len(listened) == before
    await rig.hear(QUIET, 2.1)
    assert len(listened) == before + 1


async def test_a_speaker_that_fails_leaves_it_waiting(rig: Rig) -> None:
    rig.streams.error = "no speaker"
    rig.conversation.press()
    await settle()
    assert rig.observer.notices[-2] == "no speaker"
    assert 'Jarvis" by voice is off' in rig.observer.notices[-1]
