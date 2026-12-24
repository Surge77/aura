"""The look key in a conversation (ADR-0029)."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from conversation_rig import SPEECH, Rig, open_rig, settle
from jarvis.session.ports import State
from jarvis.voice.base import Picture

PICTURE = Picture(b"jpeg", "[the screen]")


@pytest.fixture
async def rig(tmp_path: Path) -> AsyncIterator[Rig]:
    async with open_rig(tmp_path) as rig:
        yield rig


async def look(rig: Rig) -> None:
    rig.conversation.look(lambda: PICTURE)
    await settle()


async def test_the_look_key_sends_its_picture_with_the_next_words_only(rig: Rig) -> None:
    await look(rig)
    assert rig.session.state is State.LISTENING
    assert rig.fake.sent == []  # nothing leaves before the user speaks

    await rig.hear(SPEECH, 0.5)
    await rig.press()
    await rig.answer()
    await rig.press()
    await rig.hear(SPEECH, 0.5)

    kinds = rig.fake.sent_kinds()
    assert kinds[:2] == ["picture", "audio"]
    assert kinds.count("picture") == 1


async def test_the_look_key_in_mid_sentence_does_not_end_it(rig: Rig) -> None:
    await rig.press()
    await rig.hear(SPEECH, 0.5)
    await look(rig)
    await rig.hear(SPEECH, 0.5)

    kinds = rig.fake.sent_kinds()
    assert "end_turn" not in kinds
    assert 0 < kinds.index("picture") < len(kinds) - 1


async def test_the_look_key_interrupts_jarvis(rig: Rig) -> None:
    await rig.press()
    await rig.hear(SPEECH, 0.5)
    await rig.press()
    await rig.answer(finished=False)

    await look(rig)

    assert not rig.playback.playing
    await rig.hear(SPEECH, 0.5)
    assert "picture" in rig.fake.sent_kinds()


async def test_a_picture_nobody_talks_about_is_dropped(rig: Rig) -> None:
    await look(rig)
    await rig.press()  # closes the microphone
    assert not rig.streams.live
    await rig.press()
    await rig.hear(SPEECH, 0.5)
    assert "picture" not in rig.fake.sent_kinds()


async def test_a_picture_that_is_ready_too_late_changes_nothing(rig: Rig) -> None:
    started, ready = threading.Event(), threading.Event()

    def slowly() -> Picture:
        started.set()
        ready.wait(2)
        return PICTURE

    await rig.press()
    looking = asyncio.create_task(asyncio.to_thread(rig.conversation.look, slowly))
    await asyncio.to_thread(started.wait, 2)  # the key is down, the picture is not there yet
    await rig.press()  # closes the microphone
    ready.set()
    await looking
    await settle()
    assert not rig.streams.live  # not opened again
    await rig.press()
    await rig.hear(SPEECH, 0.5)
    assert "picture" not in rig.fake.sent_kinds()
