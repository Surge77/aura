"""Only the user's speech may leave the machine, and all of it must (ADR-0019)."""

from __future__ import annotations

from ears_rig import Gate, Turns, hear, make
from jarvis.audio.ears import Ears
from jarvis.audio.echo import MIC_FRAME_BYTES
from jarvis.audio.vad import WINDOW_BYTES
from jarvis.session.ports import Onset


async def test_silence_is_never_sent() -> None:
    ears, turns = make()
    await hear(ears, 1, 100)

    assert turns.log == []
    assert turns.audio == b""


async def test_an_utterance_is_sent_with_the_moments_before_it() -> None:
    ears, turns = make()
    await hear(ears, 1, 20)
    await hear(ears, 90, 10)
    assert ears.talking
    await hear(ears, 1, 12)

    assert turns.log == ["onset", "end"]
    assert not ears.talking
    # 9 windows of pre-roll include the 3 that proved it was speech; then 7 more, then 12 silent.
    assert len(turns.audio) == WINDOW_BYTES * (9 + 7 + 12)
    assert turns.audio.count(90) == WINDOW_BYTES * 10  # every spoken sample, once
    assert turns.audio[:1] == b"\x01"


async def test_the_next_utterance_starts_clean() -> None:
    ears, turns = make()
    await hear(ears, 90, 5)
    await hear(ears, 1, 12)
    turns.audio.clear()
    await hear(ears, 1, 30)
    assert turns.audio == b""

    await hear(ears, 80, 3)
    assert turns.log == ["onset", "end", "onset"]
    assert turns.audio.count(80) == WINDOW_BYTES * 3


async def test_finishing_by_hand_ends_the_turn_once() -> None:
    ears, turns = make()
    await hear(ears, 90, 5)
    await ears.finish()
    await ears.finish()
    await hear(ears, 1, 20)

    assert turns.log == ["onset", "end"]


async def test_finishing_without_speech_sends_nothing() -> None:
    ears, turns = make()
    await hear(ears, 1, 5)
    await ears.finish()

    assert turns.log == []


async def test_half_duplex_ends_the_turn_and_hears_nothing_until_jarvis_stops() -> None:
    gate = Gate()
    ears, turns = make(gate)
    await hear(ears, 90, 5)
    gate.listening = False
    await hear(ears, 90, 20)
    assert turns.log == ["onset", "end"]

    gate.listening = True
    await hear(ears, 90, 3)
    assert turns.log == ["onset", "end", "onset"]


# --- other people in the room (ADR-0023) -----------------------------------------------------

USER, NEARBY, ACROSS = (60, 60), (60, 20), (60, 6)  # -9.5 and -20 dB from the user


async def speak(ears: Ears, voice: tuple[int, int], windows: int) -> None:
    """Speech at a level: the low byte says how sure the detector is, the high one how loud."""
    pcm = bytes(voice) * (WINDOW_BYTES // 2 * windows)
    for i in range(0, len(pcm), MIC_FRAME_BYTES):
        await ears.hear(pcm[i : i + MIC_FRAME_BYTES])


async def take_a_turn(ears: Ears, turns: Turns, voice: tuple[int, int] = USER) -> None:
    turns.onset = Onset.TURN
    await speak(ears, voice, 20)
    await hear(ears, 1, 13)
    turns.understood += 1  # the server made out words
    turns.log.clear()


async def test_a_quieter_voice_does_not_keep_the_users_turn_open() -> None:
    ears, turns = make()
    await speak(ears, USER, 10)
    await speak(ears, ACROSS, 40)

    assert turns.log[:2] == ["onset", "end"]


async def test_a_quieter_voice_does_not_interrupt_jarvis() -> None:
    ears, turns = make()
    await take_a_turn(ears, turns)

    turns.onset = Onset.OVER_JARVIS
    await speak(ears, ACROSS, 40)
    await hear(ears, 1, 13)
    assert turns.log == ["onset", "dismiss"]

    await speak(ears, USER, 10)
    assert turns.log == ["onset", "dismiss", "onset", "confirm"]


async def test_a_voice_about_as_loud_as_the_users_still_interrupts() -> None:
    ears, turns = make()  # the limit of judging by loudness: only the server can tell now
    await take_a_turn(ears, turns)
    turns.onset = Onset.OVER_JARVIS
    await speak(ears, NEARBY, 10)

    assert turns.log == ["onset", "confirm"]


async def test_the_user_can_speak_up_over_somebody_else() -> None:
    ears, turns = make()
    await take_a_turn(ears, turns)

    turns.onset = Onset.OVER_JARVIS
    await speak(ears, ACROSS, 60)
    await speak(ears, USER, 19)

    assert turns.log == ["onset", "confirm"]


async def test_only_turns_the_server_understood_teach_how_loud_the_user_is() -> None:
    ears, turns = make()
    await take_a_turn(ears, turns)
    turns.understood -= 1  # it made out no words: a door, or a laugh

    turns.onset = Onset.OVER_JARVIS
    await speak(ears, ACROSS, 10)

    assert turns.log == ["onset", "confirm"]
