"""The latency bench: 50 recorded questions through the whole voice loop, against gemini-4-live.

Everything is real (voice detector, echo canceller, session, tools, Gemini) except the devices: a
simulated room plays the recordings into the microphone in real time and takes the speaker's
output (`room.py`). The trace marks the true end of each recording, so the numbers start where the
user stops talking. Then AURA is interrupted by voice a few times, to time how fast it goes quiet.

Rebuild the recordings first: uv run python bench/make_utterances.py
Run: uv run python bench/latency.py [--speakers] [--count 50] [--barge-ins 10]
With --real, the laptop's own speaker and microphone array replace the simulated room: the
questions are played out loud (`mouth.py`). Keep the room quiet.

Writes bench/results/latency.<room>.<time>.json and the trace next to it (timings only).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
import wave
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

from aura.audio.devices import AudioStreams, choose, list_devices
from aura.audio.ears import Ears
from aura.audio.echo import EchoMode, make_cleaner
from aura.audio.playback import Playback
from aura.audio.vad import Silero
from aura.conversation import Conversation
from aura.latency import stats, summary
from aura.policy import Policy
from aura.prompt import SYSTEM_INSTRUCTION
from aura.session.events import LinkState
from aura.session.orchestrator import Session
from aura.session.ports import QuietObserver, State
from aura.talk import read_only_tools
from aura.trace import Record, SoundWatch, Trace, TracedBackend, TracedObserver, TracedTurns
from aura.voice.gemini_live import MODEL, GeminiLiveBackend, LiveSettings
from mouth import Mouth
from room import Room, trimmed

HERE = Path(__file__).parent
ROOT = HERE.parent
RESULTS = HERE / "results"
FRESH_EVERY = 10  # a new conversation every N questions keeps the prompt, and the quota, small
ANSWER_TIMEOUT_S = 45.0
REAL_MICROPHONE, REAL_SPEAKER = "Array", "Speaker"  # the laptop's own


def load_utterances(count: int) -> list[npt.NDArray[np.int16]]:
    paths = sorted((HERE / "utterances").glob("*.wav"))
    if len(paths) < count:
        sys.exit(f"found {len(paths)} recordings; run bench/make_utterances.py first")
    speech: list[npt.NDArray[np.int16]] = []
    for path in paths[:count]:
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


class Bench:
    def __init__(self, speakers: bool, trace: Trace, real: bool) -> None:
        self.trace = trace
        loop = asyncio.get_running_loop()
        policy = Policy(ROOT)
        registry = read_only_tools(policy)
        live = GeminiLiveBackend(
            registry.declarations(), LiveSettings(system_instruction=SYSTEM_INSTRUCTION)
        )
        observer = TracedObserver(QuietObserver(), trace)

        def drained() -> None:
            loop.call_soon_threadsafe(self.session.playback_drained)

        self.playback = Playback(on_drained=drained)
        self.session = Session(
            TracedBackend(live, trace), registry, policy, self.playback, observer=observer
        )
        echo = EchoMode.CANCEL if speakers else EchoMode.OFF
        ears = Ears(TracedTurns(self.session, trace), make_cleaner(echo, self.playback), Silero())
        watch = SoundWatch(self.playback.render, trace)
        rooms: list[Room | Mouth] = []

        def streams(on_frame: Callable[[bytes], None], on_lost: Callable[[], None]) -> Room | Mouth:
            if not rooms:
                rooms.append(
                    self._mouth(watch, on_frame, on_lost)
                    if real
                    else Room(watch, on_frame, speakers=speakers, on_said=self._said)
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

    def _seen(self, event: str, after: int) -> bool:
        return any(r["event"] == event for r in self.trace.records[after:])

    def _at_rest(self) -> bool:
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
        await until(lambda: link.state is not LinkState.READY, 2)

    async def ready(self) -> None:
        """Connected, quiet, within the quota, and the microphone open."""
        await until(lambda: self.session.link.state is LinkState.READY, 30)
        prompt = next(
            (r["prompt"] for r in reversed(self.trace.records) if r["event"] == "usage"), 0
        )
        wait = self.session.quota.seconds_until_affordable(prompt)
        if wait > 0:
            print(f"  quota: waiting {wait:.0f} s", flush=True)
            await asyncio.sleep(wait + 0.5)
        if not self.talk.open:
            self.talk.press()
            await until(lambda: self.talk.open, 5)
        await asyncio.sleep(0.5)

    async def ask(self, speech: npt.NDArray[np.int16]) -> dict[str, Any]:
        start = len(self.trace.records)
        self.room.say(speech)
        answered = await until(lambda: self._seen("end_turn", start), 15) and await until(
            self._at_rest, ANSWER_TIMEOUT_S
        )
        if not answered:
            self.trace.mark("timeout")
            self.session.hush()
        return turn_numbers(self.trace.records[start:])

    async def barge_in(self, question: npt.NDArray[np.int16], cut: npt.NDArray[np.int16]) -> bool:
        start = len(self.trace.records)
        self.room.say(question)
        if not await until(lambda: self._seen("first_sound", start), 30):
            return False
        await asyncio.sleep(1.0)
        if self.session.state is not State.SPEAKING:
            return False  # the answer was over too soon to interrupt
        self.trace.mark("barge_in")
        self.room.say(cut)
        await until(lambda: self.session.state is not State.SPEAKING, 8)
        await until(self._at_rest, ANSWER_TIMEOUT_S)  # the interruption gets its own answer
        return True


def turn_numbers(records: list[Record]) -> dict[str, Any]:
    result = summary(records)
    tools = [r["name"] for r in records if r["event"] == "tool_call"]
    first: dict[str, Any] = {}
    for key in ("to_first_audio_ms", "to_first_sound_ms"):
        value = result[key]
        first[key] = value["p50"] if isinstance(value, dict) else None
    return first | {"tools": tools, "timeout": any(r["event"] == "timeout" for r in records)}


async def run(args: argparse.Namespace, trace: Trace, result: dict[str, Any]) -> None:
    speech = load_utterances(max(args.count, args.barge_ins + 1))
    bench = Bench(args.speakers or args.real, trace, args.real)
    task = asyncio.create_task(bench.talk.run())
    await bench.session.start()
    try:
        trace.mark("phase", name="latency")
        per_turn: list[dict[str, Any]] = []
        for i, utterance in enumerate(speech[: args.count]):
            if i and i % FRESH_EVERY == 0:
                await bench.fresh()
            await bench.ready()
            per_turn.append(numbers := await bench.ask(utterance))
            print(f"{i + 1:>3} {numbers}", flush=True)
        result["per_turn"] = per_turn
        result["questions_answered"] = sum(t["to_first_audio_ms"] is not None for t in per_turn)
        levels = [r["level"] for r in trace.records if r["event"] == "speech_end" and "level" in r]
        if levels:  # out loud: how loud each question reached the microphone
            result["question_level"] = stats(levels)
        result["latency"] = summary(trace.records)
        cut_from = len(trace.records)
        trace.mark("phase", name="barge_in")
        tried = 0
        for j in range(args.barge_ins):
            await bench.fresh()
            await bench.ready()
            timed = await bench.barge_in(speech[j], speech[-1 - j])
            tried += timed
            print(f"barge-in {j + 1}: {'timed' if timed else 'skipped'}", flush=True)
        result["barge_in"] = summary(trace.records[cut_from:])["barge_in_to_silent_ms"]
        result["barge_ins_skipped"] = args.barge_ins - tried
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await bench.session.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--speakers", action="store_true", help="AURA's voice reaches the mic")
    parser.add_argument("--real", action="store_true", help="the laptop's speaker and mic array")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--barge-ins", type=int, default=10)
    args = parser.parse_args()
    room = "real-speakers" if args.real else "speakers" if args.speakers else "headphones"
    stamp = time.strftime("%Y%m%dT%H%M%S")
    RESULTS.mkdir(exist_ok=True)
    trace_path = RESULTS / f"latency.{room}.{stamp}.trace.jsonl"
    trace = Trace(trace_path)
    result: dict[str, Any] = {
        "model": MODEL,
        "room": "laptop speaker and mic array, out loud" if args.real else f"simulated, {room}",
        "echo": "cancel" if args.speakers or args.real else "off",
        "speech": "Windows voices (bench/make_utterances.py)",
        "first_sound_excludes": "the device's output latency",
        "trace": trace_path.name,
    }
    try:
        asyncio.run(run(args, trace, result))
    except Exception as exc:  # the failure is the finding, with everything measured before it
        result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        trace.close()
    path = RESULTS / f"latency.{room}.{stamp}.json"
    path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "per_turn"}, indent=2))
    print(f"\nsaved {path}")


if __name__ == "__main__":
    main()
