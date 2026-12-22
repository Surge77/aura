"""What the talk key does at each moment, with a fake microphone and the scripted backend."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from aura.audio.devices import AudioDeviceError
from aura.audio.ears import Ears
from aura.audio.echo import MIC_FRAME_BYTES, Trusting
from aura.audio.playback import Playback
from aura.conversation import Conversation
from aura.gate import Gate
from aura.policy import Policy
from aura.session.events import LinkSettings, LinkState
from aura.session.orchestrator import Session
from aura.session.ports import State
from aura.tools.base import ToolRegistry
from aura.voice.base import AudioOut, Picture, TurnComplete, Usage
from aura.voice.fake import FakeBackend
from helpers import RecordingObserver, wait_until

SPEECH = b"\x5a" * MIC_FRAME_BYTES
QUIET = b"\x01" * MIC_FRAME_BYTES


class LoudnessModel:
    def probability(self, window: bytes) -> float:
        return window[0] / 100

    def reset(self) -> None:
        pass


class FakeStreams:
    def __init__(self, on_frame: Callable[[bytes], None], on_lost: Callable[[], None]) -> None:
        self.on_frame = on_frame
        self.on_lost = on_lost
        self.opens = 0
        self.live = False
        self.error: str | None = None

    def open(self) -> float:
        if self.error:
            raise AudioDeviceError(self.error)
        self.opens += 1
        self.live = True
        return 0.0

    def close(self) -> None:
        self.live = False


@dataclass
class Rig:
    session: Session
    fake: FakeBackend
    playback: Playback
    observer: RecordingObserver
    now: list[float] = field(default_factory=lambda: [1000.0])
    streams: FakeStreams = field(init=False)
    conversation: Conversation = field(init=False)

    def make_streams(
        self, on_frame: Callable[[bytes], None], on_lost: Callable[[], None]
    ) -> FakeStreams:
        self.streams = FakeStreams(on_frame, on_lost)
        return self.streams

    async def press(self) -> None:
        self.conversation.press()
        await settle()

    async def hear(self, frame: bytes, seconds: float) -> None:
        for _ in range(round(seconds * 100)):
            self.streams.on_frame(frame)
            self.now[0] += 0.01
        await settle()

    async def answer(self, *, finished: bool = True) -> None:
        self.fake.emit(AudioOut(b"\1\0" * 2400), *([TurnComplete()] if finished else []))
        await wait_until(lambda: self.playback.playing)
        await settle()


async def settle() -> None:
    for _ in range(20):
        await asyncio.sleep(0)


@pytest.fixture
async def rig(tmp_path: Path) -> AsyncIterator[Rig]:
    fake, observer, playback = FakeBackend(), RecordingObserver(), Playback()
    session = Session(
        fake,
        ToolRegistry(),
        Gate(Policy(tmp_path)),
        playback,
        observer=observer,
        link_settings=LinkSettings(backoff_s=(0.01,), poll_s=0.005, answer_wait_s=0.05),
    )
    made = Rig(session, fake, playback, observer)
    ears = Ears(session, Trusting(), LoudnessModel())
    made.conversation = Conversation(
        session, playback, ears, observer, made.make_streams, clock=lambda: made.now[0]
    )
    await session.start()
    await wait_until(lambda: session.link.state is LinkState.READY)
    task = asyncio.create_task(made.conversation.run())
    yield made
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert not made.streams.live  # whatever happened, the microphone ends up closed
    await session.close()


async def test_the_microphone_is_closed_until_the_key(rig: Rig) -> None:
    assert rig.streams.opens == 0

    await rig.press()

    assert rig.streams.live
    assert rig.session.state is State.LISTENING


async def test_a_spoken_question_is_answered_aloud(rig: Rig) -> None:
    await rig.press()
    await rig.hear(SPEECH, 0.5)
    await rig.hear(QUIET, 0.5)
    assert rig.session.state is State.THINKING
    assert rig.fake.sent_kinds()[-1] == "end_turn"

    await rig.answer()
    assert rig.session.state is State.SPEAKING
    assert rig.streams.live  # still open, so the user can interrupt or go on


async def test_the_key_while_talking_ends_the_turn_at_once(rig: Rig) -> None:
    await rig.press()
    await rig.hear(SPEECH, 0.5)
    await rig.press()

    assert rig.session.state is State.THINKING
    assert rig.fake.sent_kinds()[-1] == "end_turn"
    assert rig.streams.live


async def test_the_key_interrupts_aura_and_listens(rig: Rig) -> None:
    await rig.press()
    await rig.hear(SPEECH, 0.5)
    await rig.press()
    await rig.answer(finished=False)

    await rig.press()

    assert not rig.playback.playing
    assert rig.session.state is State.LISTENING
    assert rig.streams.live


async def test_the_key_interrupts_aura_while_somebody_else_talks(rig: Rig) -> None:
    await rig.press()
    await rig.hear(SPEECH, 0.5)
    await rig.press()
    await rig.answer(finished=False)
    await rig.hear(SPEECH, 0.2)  # over AURA, and not taken for the user yet
    assert rig.playback.playing

    await rig.press()

    assert not rig.playback.playing
    assert rig.session.state is State.LISTENING


async def test_the_key_with_nothing_going_on_closes_the_microphone(rig: Rig) -> None:
    await rig.press()
    await rig.press()

    assert not rig.streams.live
    assert rig.session.state is State.IDLE
    assert rig.fake.sent_kinds() == []


async def test_an_unused_microphone_closes_itself(rig: Rig) -> None:
    await rig.press()
    await rig.hear(QUIET, 19.9)
    assert rig.streams.live
    await rig.hear(QUIET, 0.2)

    assert not rig.streams.live
    assert "nobody has spoken" in rig.observer.notices[-1]


async def test_the_microphone_stays_open_while_aura_speaks(rig: Rig) -> None:
    await rig.press()
    await rig.hear(SPEECH, 0.5)
    await rig.press()
    await rig.answer()
    await rig.hear(QUIET, 30)

    assert rig.streams.live


async def test_noise_that_is_never_answered_does_not_think_for_ever(rig: Rig) -> None:
    await rig.press()
    await rig.hear(SPEECH, 0.2)
    await rig.hear(QUIET, 0.5)
    assert rig.session.state is State.THINKING

    await asyncio.sleep(0.1)  # answer_wait_s, and a few ticks of Windows' 16 ms clock
    await rig.hear(QUIET, 0.01)
    assert rig.session.state is State.IDLE


async def test_a_microphone_that_will_not_open_is_explained(rig: Rig) -> None:
    rig.streams.error = "could not open the headset"
    await rig.press()

    assert rig.observer.notices == ["could not open the headset"]
    assert rig.session.state is State.IDLE

    rig.streams.error = None
    await rig.press()
    assert rig.streams.live


async def test_a_lost_device_closes_the_conversation_and_drops_the_answer(rig: Rig) -> None:
    await rig.press()
    await rig.hear(SPEECH, 0.5)
    await rig.press()
    await rig.answer(finished=False)

    rig.streams.on_lost()
    await settle()
    assert not rig.streams.live
    assert "went away" in rig.observer.notices[-1]

    rig.fake.emit(AudioOut(b"\2\0" * 2400), TurnComplete())
    await settle()
    assert not rig.playback.playing
    assert rig.session.state is State.IDLE


async def test_no_microphone_when_the_quota_refuses(rig: Rig) -> None:
    rig.fake.emit(Usage(prompt_tokens=40_000, response_tokens=24_000))
    await wait_until(lambda: rig.session.budget.meter.used() > 0)
    await rig.press()

    assert not rig.streams.live
    assert "limit reached" in rig.observer.notices[-1]


async def test_a_stuck_loop_drops_the_oldest_frames_and_counts_them(rig: Rig) -> None:
    await rig.press()
    for _ in range(600):  # all before the loop gets a turn
        rig.streams.on_frame(QUIET)
    await settle()

    assert rig.conversation.dropped_frames == 100


PICTURE = Picture(b"jpeg", "[the screen]")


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


async def test_a_picture_that_is_ready_too_late_changes_nothing(rig: Rig) -> None:
    ready = threading.Event()

    def slowly() -> Picture:
        ready.wait(2)
        return PICTURE

    await rig.press()
    looking = asyncio.create_task(asyncio.to_thread(rig.conversation.look, slowly))
    await asyncio.sleep(0.05)  # the key is down, the picture is not there yet
    await rig.press()  # closes the microphone
    ready.set()
    await looking
    await settle()
    assert not rig.streams.live  # not opened again
    await rig.press()
    await rig.hear(SPEECH, 0.5)
    assert "picture" not in rig.fake.sent_kinds()
