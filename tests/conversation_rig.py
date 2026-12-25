"""A conversation with everything but the sound card and the server."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path

from helpers import RecordingObserver, wait_until
from jarvis.audio.devices import AudioDeviceError
from jarvis.audio.ears import Ears
from jarvis.audio.echo import MIC_FRAME_BYTES, Trusting
from jarvis.audio.playback import Playback
from jarvis.audio.standby import Standby
from jarvis.conversation import Conversation
from jarvis.gate import Gate
from jarvis.policy import Policy
from jarvis.session.events import LinkSettings, LinkState
from jarvis.session.orchestrator import Session
from jarvis.tools.base import ToolRegistry
from jarvis.voice.base import AudioOut, TurnComplete
from jarvis.voice.fake import FakeBackend

SPEECH = b"\x5a" * MIC_FRAME_BYTES
QUIET = b"\x01" * MIC_FRAME_BYTES


class LoudnessModel:
    def probability(self, window: bytes) -> float:
        return window[0] / 100

    def reset(self) -> None:
        pass


class CountingCleaner(Trusting):
    def __init__(self) -> None:
        self.starts = 0

    def start_over(self) -> None:
        self.starts += 1


class FakeStreams:
    def __init__(self, on_frame: Callable[[bytes], None], on_lost: Callable[[], None]) -> None:
        self.on_frame = on_frame
        self.on_lost = on_lost
        self.opens = 0
        self.live = False  # microphone and speaker
        self.waiting = False  # the microphone alone
        self.error: str | None = None
        self.stale = False

    def lost(self) -> None:
        self.on_lost()

    def open(self) -> float:
        if self.error:
            raise AudioDeviceError(self.error)
        self.opens += 1
        self.live, self.waiting = True, False
        return 0.0

    def listen(self) -> None:
        if self.error:
            raise AudioDeviceError(self.error)
        self.live, self.waiting = False, True

    def close(self) -> None:
        self.live = self.waiting = False


@dataclass
class Rig:
    session: Session
    fake: FakeBackend
    playback: Playback
    observer: RecordingObserver
    cleaner: CountingCleaner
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


@asynccontextmanager
async def open_rig(
    tmp_path: Path, standby: Standby | None = None, locked: Callable[[], bool] = lambda: False
) -> AsyncGenerator[Rig]:
    fake, observer, playback = FakeBackend(), RecordingObserver(), Playback()
    session = Session(
        fake,
        ToolRegistry(),
        Gate(Policy(tmp_path)),
        playback,
        observer=observer,
        link_settings=LinkSettings(backoff_s=(0.01,), poll_s=0.005, answer_wait_s=0.05),
    )
    made = Rig(session, fake, playback, observer, CountingCleaner())
    ears = Ears(session, made.cleaner, LoudnessModel())
    made.conversation = Conversation(
        session,
        playback,
        ears,
        observer,
        made.make_streams,
        standby=standby,
        locked=locked,
        clock=lambda: made.now[0],
    )
    await session.start()
    await wait_until(lambda: session.link.state is LinkState.READY)
    task = asyncio.create_task(made.conversation.run())
    yield made
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert (
        not made.streams.live and not made.streams.waiting
    )  # whatever happened, the microphone ends up closed
    await session.close()
