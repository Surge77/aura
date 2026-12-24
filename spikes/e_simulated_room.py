"""Spike E: the whole voice loop against gemini-4-live, in a simulated room.

Everything is real (talk key logic, echo canceller, voice detector, session, Gemini) except the
devices. A thread stands in for both audio callbacks: every 10 ms it takes a block from playback
and hands over a microphone frame made of that sound, delayed, smeared and halved as a laptop
would hear it, plus room tone and, at chosen moments, a recorded user. Nothing is played or
recorded, so it can run anywhere; a real room is still the test that counts (ADR-0004).

Turn 1: the user asks a question and then keeps quiet through the whole answer. Any interruption
is Jarvis hearing itself. Turn 2: the user asks again, and talks over the answer (or, in
half-duplex, where Jarvis cannot hear that, presses the talk key).

Run: uv run python spikes/e_simulated_room.py [--echo cancel|off|half-duplex]
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
from common import MODEL, save

from jarvis.audio.ears import Ears
from jarvis.audio.echo import EchoMode, make_cleaner
from jarvis.audio.playback import Playback
from jarvis.audio.vad import Silero
from jarvis.conversation import Conversation
from jarvis.gate import Gate
from jarvis.policy import Policy
from jarvis.prompt import SYSTEM_INSTRUCTION
from jarvis.session.events import LinkState
from jarvis.session.orchestrator import Session
from jarvis.session.ports import State
from jarvis.toolbox import read_only_tools
from jarvis.voice.base import AudioOut, HeardText, Interrupted, ToolCall, VoiceEvent
from jarvis.voice.gemini_live import GeminiLiveBackend, LiveSettings

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from speech import at_microphone_rate, load

MIC, OUT = 160, 240  # samples per 10 ms
DELAY_S, GAIN = 0.06, 0.5
T0 = time.perf_counter()


def now_ms() -> float:
    return round((time.perf_counter() - T0) * 1000, 1)


class Room:
    """`AudioStreams` without devices."""

    def __init__(
        self, playback: Playback, on_frame: Callable[[bytes], None], on_lost: Callable[[], None]
    ) -> None:
        self._playback, self._on_frame = playback, on_frame
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._user = np.zeros(0)
        self._lock = threading.Lock()
        self.user_spoke_until = 0.0  # ms, the end of the recorded speech
        self.first_sound: float | None = None  # ms, since last reset
        self.last_loud: float | None = None

    def say(self, speech: np.ndarray) -> None:
        with self._lock:
            self._user = speech.astype(np.float64)
            self.user_spoke_until = now_ms() + len(speech) / 16

    def open(self) -> float:
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return 0.02

    def close(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        decay = np.exp(-np.arange(MIC * 3) / 96.0)
        decay /= decay.sum()
        air = np.zeros(round(DELAY_S * 16_000) + MIC * 4)  # sound on its way to the microphone
        rng = np.random.default_rng(3)
        at = np.linspace(0, OUT - 1, MIC)
        due = time.perf_counter()
        while not self._stop.is_set():
            block = np.frombuffer(self._playback.render(OUT), dtype=np.int16).astype(np.float64)
            if np.abs(block).max() > 300:
                self.first_sound = self.first_sound or now_ms()
                self.last_loud = now_ms()
            echo = np.convolve(np.interp(at, np.arange(OUT), block), decay) * GAIN
            start = round(DELAY_S * 16_000)
            air[start : start + len(echo)] += echo
            mic = air[:MIC] + rng.normal(0, 30, MIC)
            air = np.concatenate([air[MIC:], np.zeros(MIC)])
            with self._lock:
                said, self._user = self._user[:MIC], self._user[MIC:]
            mic[: len(said)] += said
            self._on_frame(np.clip(mic, -32768, 32767).astype(np.int16).tobytes())
            due += 0.01
            time.sleep(max(0.0, due - time.perf_counter()))


class Observer:
    def __init__(self) -> None:
        self.log: list[dict[str, Any]] = []
        self.said = self.heard = ""

    def on_state(self, state: State) -> None:
        self.log.append({"ms": now_ms(), "state": str(state)})

    def on_notice(self, text: str) -> None:
        self.log.append({"ms": now_ms(), "notice": text})

    def on_caption(self, who: str, text: str) -> None:
        if who == "jarvis":
            self.said += text
        else:
            self.heard += text

    def take(self) -> dict[str, str]:
        out = {"said": self.said.strip(), "heard": self.heard.strip()}
        self.said = self.heard = ""
        return out


class Recording(GeminiLiveBackend):
    """The real adapter, noting when each event crosses it."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.seen: list[tuple[float, VoiceEvent | str]] = []

    async def end_turn(self) -> None:
        self.seen.append((now_ms(), "end_turn"))
        await super().end_turn()

    async def events(self):  # type: ignore[no-untyped-def]
        async for event in super().events():
            self.seen.append((now_ms(), event))
            yield event

    def first(self, kind: Any, after: float) -> float | None:
        return next(
            (t for t, e in self.seen if t >= after and (e == kind or type(e) is kind)), None
        )


class Ducks(Playback):
    ducks = 0
    ducked_at: float | None = None
    flushed_at: float | None = None

    def duck(self) -> None:
        self.ducks += 1
        self.ducked_at = self.ducked_at or now_ms()
        super().duck()

    def flush(self) -> None:
        self.flushed_at = self.flushed_at or now_ms()
        super().flush()


async def until(predicate: Callable[[], bool], seconds: float, what: str) -> None:
    deadline = time.perf_counter() + seconds
    while not predicate():
        if time.perf_counter() > deadline:
            raise TimeoutError(f"timed out waiting for {what}")
        await asyncio.sleep(0.01)


def since(start: float, end: float | None) -> float | None:
    return None if end is None else round(end - start, 1)


async def run(mode: EchoMode, result: dict[str, Any]) -> None:
    loop = asyncio.get_running_loop()
    registry = read_only_tools(policy := Policy(ROOT))
    backend = Recording(
        registry.declarations(),
        LiveSettings(model=MODEL, system_instruction=lambda: SYSTEM_INSTRUCTION),
    )

    def drained() -> None:
        loop.call_soon_threadsafe(session.playback_drained)

    playback, observer = Ducks(on_drained=drained), Observer()
    session = Session(backend, registry, Gate(policy), playback, observer=observer)
    ears = Ears(session, make_cleaner(mode, playback), Silero())
    rooms: list[Room] = []

    def streams(on_frame: Callable[[bytes], None], on_lost: Callable[[], None]) -> Room:
        rooms.append(Room(playback, on_frame, on_lost))
        return rooms[0]

    talk = Conversation(session, playback, ears, observer, streams)
    room = rooms[0]
    question = at_microphone_rate(load("question"))
    voiced = np.flatnonzero(np.abs(question) > 500)
    question = question[: voiced[-1]]  # ends on its last voiced sample: where latency starts
    await session.start()
    task = asyncio.create_task(talk.run())
    try:
        await until(lambda: session.link.state is LinkState.READY, 20, "connect")

        talk.press()
        await asyncio.sleep(0.7)
        room.say(question)
        spoke_until = room.user_spoke_until
        await until(lambda: room.first_sound is not None, 20, "the first word")
        await until(lambda: session.state is State.IDLE, 25, "the end of the answer")
        end_turn = backend.first("end_turn", spoke_until - 500)
        audio = backend.first(AudioOut, spoke_until)
        result["question"] = observer.take() | {
            "last_word_to_end_turn_ms": since(spoke_until, end_turn),
            "last_word_to_audio_received_ms": since(spoke_until, audio),
            "last_word_to_first_sound_ms": since(spoke_until, room.first_sound),
            "tools": [e.name for _, e in backend.seen if isinstance(e, ToolCall)],
            "self_interruptions": sum(isinstance(e, Interrupted) for _, e in backend.seen),
            "false_onsets": playback.ducks,
        }

        room.first_sound = playback.ducked_at = playback.flushed_at = None
        room.say(question)
        await until(lambda: room.first_sound is not None, 20, "the second answer")
        await asyncio.sleep(1.0)
        barge_in = now_ms()
        by_voice = mode is not EchoMode.HALF_DUPLEX
        if by_voice:
            room.say(question)
        else:
            talk.press()
        await until(lambda: playback.flushed_at is not None, 8, "Jarvis to stop")
        stopped = now_ms()
        result["barge_in"] = {
            "by": "voice" if by_voice else "talk key",
            "user_onset_to_ducked_ms": since(barge_in, playback.ducked_at),
            "user_onset_to_silent_ms": since(barge_in, stopped),
            "interrupted_ms": since(barge_in, backend.first(Interrupted, barge_in)),
            "transcript_ms": since(barge_in, backend.first(HeardText, barge_in)),
        }
    finally:
        result["states"] = observer.log
        result["dropped_frames"] = talk.dropped_frames
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await session.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--echo", type=EchoMode, choices=list(EchoMode), default=EchoMode.CANCEL)
    mode = parser.parse_args().echo
    result: dict[str, Any] = {"model": MODEL, "echo": str(mode)}
    try:
        asyncio.run(asyncio.wait_for(run(mode, result), 75))
    except Exception as exc:  # spike: the failure is the finding, with everything seen before it
        result["error"] = f"{type(exc).__name__}: {exc}"
    path = save("e_simulated_room", result, mode=str(mode))
    for key, value in result.items():
        print(f"{key}: {value}")
    print(f"\nsaved {path}")


if __name__ == "__main__":
    main()
