"""Speech over Jarvis's voice: the user's, or its own echo? (ADR-0022, ADR-0023)"""

from __future__ import annotations

from ears_rig import EchoResidue, hear, make
from jarvis.audio.ears import MAX_HELD_S
from jarvis.audio.echo import Trusting
from jarvis.audio.vad import WINDOW_BYTES, WINDOW_S
from jarvis.session.ports import Onset


async def test_a_word_the_canceller_left_alone_takes_the_floor_at_once() -> None:
    ears, turns = make(onset=Onset.OVER_JARVIS)
    await hear(ears, 1, 40)
    await hear(ears, 90, 7)  # 3 windows of onset, then 4 more: 0.22 s
    assert turns.log == ["onset"]
    assert not ears.has_turn

    await hear(ears, 90, 1)  # 0.25 s
    assert turns.log == ["onset", "confirm"]
    assert ears.has_turn
    assert turns.whole == []  # not over yet

    await hear(ears, 1, 12)
    assert turns.log == ["onset", "confirm", "finish"]
    assert turns.audio == b""  # nothing was streamed
    [said] = turns.whole
    assert said.count(90) == WINDOW_BYTES * 8  # every spoken sample, once
    assert len(said) == WINDOW_BYTES * (31 + 5 + 12)  # with a second of what came before


async def test_echo_residue_over_jarvis_is_dropped() -> None:
    ears, turns = make(EchoResidue(), onset=Onset.OVER_JARVIS)
    await hear(ears, 1, 20)
    await hear(ears, 90, 12)  # 0.47 s: longer than any stray the out-loud bench heard
    await hear(ears, 1, 12)

    assert turns.log == ["onset", "dismiss"]
    assert turns.whole == []


async def test_long_speech_over_jarvis_is_no_echo_whatever_the_canceller_did() -> None:
    ears, turns = make(EchoResidue(), onset=Onset.OVER_JARVIS)
    await hear(ears, 1, 20)
    await hear(ears, 90, 18)
    assert turns.log == ["onset"]

    await hear(ears, 90, 1)  # 0.6 s
    await hear(ears, 1, 12)
    assert turns.log == ["onset", "confirm", "finish"]
    # The canceller's output goes out, every spoken window once: here only the low bytes are 90.
    assert turns.whole[0].count(90) == WINDOW_BYTES // 2 * 19


async def test_a_canceller_that_is_still_learning_is_not_believed() -> None:
    class Learning(Trusting):
        settled = False

    for cleaner, confirmed in ((Learning(), False), (Trusting(), True)):
        ears, turns = make(cleaner, onset=Onset.OVER_JARVIS)
        await hear(ears, 1, 20)
        await hear(ears, 90, 12)
        assert ("confirm" in turns.log) is confirmed
        await hear(ears, 90, 7)  # 0.6 s
        assert "confirm" in turns.log


async def test_finishing_while_unconfirmed_dismisses_and_sends_nothing() -> None:
    ears, turns = make(onset=Onset.OVER_JARVIS)
    await hear(ears, 90, 4)
    await ears.finish()

    assert turns.log == ["onset", "dismiss"]
    assert turns.whole == []


async def test_finishing_a_confirmed_interruption_sends_it() -> None:
    ears, turns = make(onset=Onset.OVER_JARVIS)
    await hear(ears, 90, 10)
    await ears.finish()
    await hear(ears, 1, 20)

    assert turns.log == ["onset", "confirm", "finish"]
    assert turns.whole[0].count(90) == WINDOW_BYTES * 10


async def test_a_room_that_never_goes_quiet_keeps_the_latest_speech() -> None:
    ears, turns = make(onset=Onset.OVER_JARVIS)
    longest = round(MAX_HELD_S / WINDOW_S)
    await hear(ears, 80, longest)
    await hear(ears, 90, 10)
    await hear(ears, 1, 12)

    [said] = turns.whole
    assert len(said) == WINDOW_BYTES * longest
    assert said.count(90) == WINDOW_BYTES * 10
