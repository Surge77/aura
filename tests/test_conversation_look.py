"""The look key in a conversation (ADR-0029)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from aura.session.ports import State
from aura.voice.base import Picture
from conversation_rig import SPEECH, Rig, open_rig, settle

PICTURE = Picture(b"jpeg", "[the screen]")


@pytest.fixture
async def rig(tmp_path: Path) -> AsyncIterator[Rig]:
    async with open_rig(tmp_path) as rig:
        yield rig


async def look(rig: Rig) -> None:
    rig.conversation.look(PICTURE)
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


async def test_the_look_key_interrupts_aura(rig: Rig) -> None:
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
