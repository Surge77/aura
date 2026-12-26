"""The whole voice loop on the bench: everything Jarvis is, in a simulated room or the real one.

Everything is real (voice detector, echo canceller, session, tools, log, Gemini) except the PC,
which only remembers what was asked of it, and the devices: a simulated room plays recordings into
the microphone in real time and takes the speaker's output (`room.py`). In `real-speakers` the
laptop's own speaker and microphone array replace it, and the recordings are played out loud
(`mouth.py`).
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import time
import wave
from collections.abc import Callable, Sequence
from pathlib import Path

HERE = Path(__file__).parent
sys.path[:0] = [str(HERE.parent / "tests")]

import numpy as np

from fake_pc import FakePc
from jarvis.audio.devices import AudioStreams, choose, list_devices
from jarvis.audio.ears import Ears
from jarvis.audio.echo import EchoMode, make_cleaner
from jarvis.audio.playback import Playback
from jarvis.audio.vad import Silero
from jarvis.audio.whose import Whose
from jarvis.audit import AuditLog
from jarvis.conversation import Conversation
from jarvis.gate import Gate
from jarvis.prompt import system_instruction
from jarvis.session.events import LinkState
from jarvis.session.orchestrator import Session
from jarvis.session.ports import State
from jarvis.session.settings import SessionSettings
from jarvis.toolbox import Desk
from jarvis.trace import SoundWatch, Trace, TracedBackend, TracedObserver, TracedTurns
from jarvis.voice.gemini_live import GeminiLiveBackend, LiveSettings
from mouth import Mouth
from room import HEADPHONES, LAPTOP, SPEAKERS, Acoustics, Room, Samples, trimmed

ROOT = HERE.parent
RESULTS = HERE / "results"
ANSWER_TIMEOUT_S = 45.0
REAL_MICROPHONE, REAL_SPEAKER = "Array", "Speaker"  # the laptop's own
ROOMS: dict[str, Acoustics | None] = {  # None: the real one
    "headphones": HEADPHONES,
    "speakers": SPEAKERS,
    "laptop": LAPTOP,
    "real-speakers": None,
}


def recordings(name: str) -> list[Samples]:
    """The set `make_utterances.py` made from <name>.txt, in the order of its lines."""
    paths = sorted((HERE / name).glob("*.wav"))
    if not paths:
        sys.exit(f"no recordings in bench/{name}; run bench/make_utterances.py first")
    speech: list[Samples] = []
    for path in paths:
        with wave.open(str(path)) as file:
            speech.append(trimmed(np.frombuffer(file.readframes(file.getnframes()), np.int16)))
    return speech


async def until(predicate: Callable[[], bool], seconds: float) -> bool:
    deadline = time.perf_counter() + seconds
    while not predicate():
        if time.perf_counter() > deadline:
            return False
        await asyncio.sleep(0.01)
    return True


class Captions:
    """What was said, in memory only: a trace never holds words."""

    def __init__(self) -> None:
        self.jarvis: list[str] = []

    def on_state(self, state: State) -> None:
        pass

    def on_notice(self, text: str) -> None:
        print(f"  notice: {text}", flush=True)

    def on_caption(self, who: str, text: str) -> None:
        if who == "jarvis":
            self.jarvis.append(text)


class Bench:
    def __init__(
        self,
        acoustics: Acoustics | None,  # None: the real room
        trace: Trace,
        people: Sequence[Samples] = (),
        whose: Whose | None = None,
    ) -> None:
        self.trace = trace
        loop = asyncio.get_running_loop()
        # What `jarvis talk` gives the model, without anybody at the approval key.
        self._home = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        home = Path(self._home.name)
        desk = Desk(ROOT, FakePc(home), print, notes=home / "n.md", projects=home / "p.txt")
        registry, told = desk.tools(), system_instruction({}, ROOT.name)
        gate = Gate(desk.policy, audit=AuditLog(home / "a.jsonl"))
        live = GeminiLiveBackend(
            registry.declarations(), LiveSettings(system_instruction=lambda: told)
        )
        self.captions = Captions()
        observer = TracedObserver(self.captions, trace)

        def drained() -> None:
            loop.call_soon_threadsafe(self.session.playback_drained)

        self.playback = Playback(on_drained=drained)
        self.session = Session(
            TracedBackend(live, trace),
            registry,
            gate,
            self.playback,
            observer=observer,
            settings=SessionSettings(knows_voice=whose is not None),
        )
        echo = EchoMode.CANCEL if acoustics is None or acoustics.echo else EchoMode.OFF
        cleaner = make_cleaner(echo, self.playback)
        self.ears = ears = Ears(TracedTurns(self.session, trace), cleaner, Silero(), whose=whose)
        watch = SoundWatch(self.playback.render, trace)
        rooms: list[Room | Mouth] = []

        def streams(on_frame: Callable[[bytes], None], on_lost: Callable[[], None]) -> Room | Mouth:
            if not rooms:
                rooms.append(
                    self._mouth(watch, on_frame, on_lost)
                    if acoustics is None
                    else Room(
                        watch,
                        on_frame,
                        acoustics=acoustics,
                        on_said=self._said,
                        people=people,
                    )
                )
            return rooms[0]

        self.talk = Conversation(self.session, self.playback, ears, observer, streams)
        self.room = rooms[0]

    def _mouth(
        self,
        render: Callable[[int], bytes],
        on_frame: Callable[[bytes], None],
        on_lost: Callable[[], None],
    ) -> Mouth:
        devices = list_devices()
        microphone = choose(devices, is_input=True, wanted=REAL_MICROPHONE)
        speaker = choose(devices, is_input=False, wanted=REAL_SPEAKER)
        print(f"real devices: {microphone.name} / {speaker.name}", flush=True)

        def heard(frame: bytes) -> None:
            mouth.hear(frame)
            on_frame(frame)

        streams = AudioStreams(  # raw: the mic's own echo canceller would delete the questions
            microphone,
            speaker,
            render=render,
            on_frame=heard,
            on_lost=on_lost,
            raw_microphone=True,
        )
        mouth = Mouth(streams, speaker, on_said=self._said)
        return mouth

    def _said(self, level: float | None = None) -> None:  # an audio thread
        if level is None:
            self.trace.mark("speech_end")
        else:
            self.trace.mark("speech_end", level=round(level))

    def seen(self, event: str, after: int) -> bool:
        return any(r["event"] == event for r in self.trace.records[after:])

    def at_rest(self) -> bool:
        return (
            self.session.state is State.IDLE
            and not self.playback.playing
            and not self.session.busy
            and not self.room.saying
        )

    async def fresh(self) -> None:
        """A new conversation, connected before the next question (no connect in the numbers)."""
        link = self.session.link
        link.recycle("bench", fresh=True)
        link.ensure_ready()
        if not await until(lambda: link.state is not LinkState.READY, 15):
            raise TimeoutError("the old conversation would not end")
        self.ears.start_over()

    async def ready(self) -> None:
        """Connected, quiet, within the quota if the service insists on it, and the microphone
        open."""
        if not await until(lambda: self.session.link.state is LinkState.READY, 30):
            raise TimeoutError("no connection: a question now would time the connecting")
        prompt = next(
            (r["prompt"] for r in reversed(self.trace.records) if r["event"] == "usage"), 0
        )
        budget = self.session.budget
        wait = budget.meter.seconds_until_affordable(prompt)
        if budget.limited and wait > 0:
            print(f"  quota: waiting {wait:.0f} s", flush=True)
            await asyncio.sleep(wait + 0.5)
        if not self.talk.open:
            self.talk.press()
            if not await until(lambda: self.talk.open, 5):
                raise TimeoutError("the microphone did not open")
        await asyncio.sleep(0.5)
