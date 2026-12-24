"""Only the user's speech may leave the machine, and all of it must (ADR-0019)."""

from __future__ import annotations

from jarvis.audio.ears import MAX_HELD_S, Ears
from jarvis.audio.echo import MIC_FRAME_BYTES, Cleaner, Trusting
from jarvis.audio.vad import WINDOW_BYTES, WINDOW_S
from jarvis.session.ports import Onset


class Turns:
    def __init__(self, onset: Onset = Onset.TURN) -> None:
        self.onset = onset
        self.log: list[str] = []
        self.audio = bytearray()
        self.whole: list[bytes] = []
        self.understood = 0

    def voice_onset(self) -> Onset:
        self.log.append("onset")
        return self.onset

    def confirm_barge_in(self) -> None:
        self.log.append("confirm")

    def dismiss_barge_in(self) -> None:
        self.log.append("dismiss")

    def finish_barge_in(self, pcm: bytes) -> None:
        self.log.append("finish")
        self.whole.append(pcm)

    async def send_audio(self, pcm: bytes) -> None:
        self.audio += pcm

    async def end_turn(self) -> None:
        self.log.append("end")


class LoudnessModel:
    """Scores a window by its first sample, so tests decide what is speech."""

    def __init__(self) -> None:
        self.resets = 0

    def probability(self, window: bytes) -> float:
        return window[0] / 100

    def reset(self) -> None:
        self.resets += 1


class EchoResidue:
    """A canceller that removed nearly everything: what is left still sounds like speech.

    It keeps each sample's low byte, the one `LoudnessModel` reads, and drops the high byte: the
    detector hears the same, but only about -48 dB of the energy is left.
    """

    def clean(self, frame: bytes) -> bytes:
        return bytes(b if i % 2 == 0 else 0 for i, b in enumerate(frame))


class Gate:
    """A cleaner that can stop listening, like half-duplex."""

    def __init__(self) -> None:
        self.listening = True

    def clean(self, frame: bytes) -> bytes | None:
        return frame if self.listening else None


def make(cleaner: Cleaner | None = None, onset: Onset = Onset.TURN) -> tuple[Ears, Turns]:
    turns = Turns(onset)
    return Ears(turns, cleaner or Trusting(), LoudnessModel()), turns


async def hear(ears: Ears, level: int, windows: int) -> None:
    """`windows` whole windows at one level, delivered in 10 ms frames."""
    pcm = bytes([level]) * (WINDOW_BYTES * windows)
    for i in range(0, len(pcm), MIC_FRAME_BYTES):
        await ears.hear(pcm[i : i + MIC_FRAME_BYTES])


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


# --- over Jarvis's voice (ADR-0022, ADR-0023) --------------------------------------------------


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
