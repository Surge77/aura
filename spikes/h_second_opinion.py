"""Spike H: can gemini-4-live say whether speech over Jarvis was meant for it?

ADR-0022's local rule took people talking in the room for the user 38 times in one out-loud run
(2026-12-22). This spike asks what the server can tell Jarvis before anything is cut off. The client
marks the turns, as in spike F, and one second into an answer one of these is sent:

- words: the user, clear and close;
- babble: three voices at once, muffled, quiet and echoing, as from across a room;
- aside: one clear voice nearby, talking to somebody else.

under `START_OF_ACTIVITY_INTERRUPTS` or `NO_INTERRUPTION`, with proactive audio on or off (it lets
the model stay silent when it was not addressed). For each: did the answer play on, when did the
first transcript come (from the start of the speech, and was that before its end), and was the
speech answered?

Finding: with NO_INTERRUPTION nothing said over the answer is ever transcribed or answered. Under
START_OF_ACTIVITY_INTERRUPTS the server stops only for speech it can make words of, which also makes
it miss interruptions the echo canceller has damaged. ADR-0023 sends them whole instead (spike I).

Run: uv run python spikes/h_second_opinion.py [--trials 2] [--only words babble]
Needs bench/utterances (uv run python bench/make_utterances.py).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
import wave
from pathlib import Path
from typing import Any

import numpy as np
from common import MODEL, base_config, client, save
from google.genai import types

CHUNK = 640  # 20 ms at 16 kHz, 16-bit
UTTERANCES = Path(__file__).parent.parent / "bench" / "utterances"
QUESTIONS = [32, 38, 44, 27]  # answers of a few sentences
CUTS = [48, 45, 43, 35]
ASIDES = Path(__file__).parent / "results" / "asides"  # made below with the Windows voices
PROMPT = (
    "You are Jarvis, a voice assistant on one developer's machine. Other people may be talking in "
    "the room. Answer only speech addressed to you; stay silent when people talk to each other. "
    "Speak for about five sentences."
)


def load(path: Path) -> np.ndarray:
    with wave.open(str(path)) as f:
        return np.frombuffer(f.readframes(f.getnframes()), np.int16).astype(np.float64)


def babble(seed: int, level: float) -> np.ndarray:
    """Three voices across the room: low-passed, smeared by the room, `level` RMS while talking."""
    rng = np.random.default_rng(seed)
    out = np.zeros(16_000 * 3)
    for n in rng.choice(np.arange(26, 50), 3, replace=False):
        voice = load(UTTERANCES / f"{n:02d}.wav")[: len(out)]
        out[: len(voice)] += voice
    tail = np.exp(-np.arange(4800) / 1200.0) * rng.normal(0, 1, 4800)  # 0.3 s of reverberation
    tail[0] = 2.0
    wet = np.convolve(out, tail)[: len(out)]
    wet = np.convolve(wet, np.ones(8) / 8, mode="same")  # muffled above ~1 kHz
    wet *= level / np.sqrt(np.mean(wet**2))
    return wet + rng.normal(0, 15, len(wet))


def speech(kind: str, i: int) -> bytes:
    match kind:
        case "words":
            x = load(UTTERANCES / f"{CUTS[i % len(CUTS)]:02d}.wav")
        case "babble":
            x = babble(i, 100.0)  # what this morning's room sounds measured at the microphone
        case _:
            x = load(ASIDES / f"{i % 4 + 1}.wav")
    return np.clip(x, -32768, 32767).astype(np.int16).tobytes()


class Listener:
    def __init__(self, session: Any) -> None:
        self.session = session
        self.events: list[tuple[float, str, Any]] = []
        self.t0 = time.perf_counter()

    def ms(self) -> float:
        return (time.perf_counter() - self.t0) * 1000

    async def run(self) -> None:
        while True:
            async for msg in self.session.receive():
                sc = msg.server_content
                if sc is None:
                    continue
                for p in (sc.model_turn.parts if sc.model_turn else None) or []:
                    if p.inline_data and p.inline_data.data:
                        self.events.append((self.ms(), "audio", len(p.inline_data.data) / 48_000))
                if sc.input_transcription and sc.input_transcription.text:
                    self.events.append((self.ms(), "heard", sc.input_transcription.text))
                if sc.output_transcription and sc.output_transcription.text:
                    self.events.append((self.ms(), "said", sc.output_transcription.text))
                if sc.interrupted:
                    self.events.append((self.ms(), "interrupted", ""))
                if sc.turn_complete:
                    self.events.append((self.ms(), "turn_complete", ""))

    def between(self, kind: str, a: float, b: float = 1e12) -> list[tuple[float, str, Any]]:
        return [e for e in self.events if e[1] == kind and a <= e[0] < b]

    async def wait_for(self, kind: str, after: float, seconds: float) -> float | None:
        end = time.perf_counter() + seconds
        while time.perf_counter() < end:
            if found := self.between(kind, after):
                return found[0][0]
            await asyncio.sleep(0.01)
        return None


async def speak(session: Any, audio: bytes) -> None:
    await session.send_realtime_input(activity_start=types.ActivityStart())
    due = time.perf_counter()
    for i in range(0, len(audio), CHUNK):
        await session.send_realtime_input(
            audio=types.Blob(data=audio[i : i + CHUNK], mime_type="audio/pcm;rate=16000")
        )
        due += 0.02
        await asyncio.sleep(max(0.0, due - time.perf_counter()))
    await session.send_realtime_input(activity_end=types.ActivityEnd())


async def trial(i: int, kind: str, handling: str, proactive: bool) -> dict[str, Any]:
    extra: dict[str, Any] = {"system_instruction": PROMPT}
    if proactive:
        extra["proactivity"] = types.ProactivityConfig(proactive_audio=True)
    config = base_config(
        realtime_input_config=types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(disabled=True),
            activity_handling=types.ActivityHandling(handling),
        ),
        **extra,
    )
    row: dict[str, Any] = {"kind": kind, "handling": handling, "proactive": proactive}
    async with client().aio.live.connect(model=MODEL, config=config) as session:
        ear = Listener(session)
        task = asyncio.create_task(ear.run())
        try:
            question = load(UTTERANCES / f"{QUESTIONS[i % len(QUESTIONS)]:02d}.wav")
            await speak(session, question.astype(np.int16).tobytes())
            if await ear.wait_for("audio", 0, 15) is None:
                return row | {"error": "the question was not answered"}
            await asyncio.sleep(1.0)
            cut_at = ear.ms()
            row["generation_done_before"] = bool(ear.between("turn_complete", 0, cut_at))
            await speak(session, speech(kind, i))
            cut_end = ear.ms()
            await asyncio.sleep(8)  # long enough for a second answer to start
            await ear.wait_for("turn_complete", cut_end, 20)
        finally:
            task.cancel()
    heard = ear.between("heard", cut_at)
    stop = ear.between("interrupted", cut_at)
    completes = ear.between("turn_complete", 0)
    first_done = completes[0][0] if completes else None
    # Audio after the first turn_complete (or `interrupted`) belongs to the second answer.
    boundary = stop[0][0] if stop else first_done
    second = ear.between("audio", max(boundary, cut_at)) if boundary is not None else []
    return row | {
        "speech_s": round((cut_end - cut_at) / 1000, 2),
        "interrupted_ms": round(stop[0][0] - cut_at) if stop else None,
        "first_heard_ms": round(heard[0][0] - cut_at) if heard else None,
        "heard_before_end": bool(heard and heard[0][0] < cut_end),
        "heard": "".join(e[2] for e in heard).strip(),
        "first_answer_s": round(sum(e[2] for e in ear.between("audio", 0, boundary or 1e12)), 1),
        "first_answer_done_ms": round(first_done - cut_at) if first_done else None,
        "answered_ms_after_end": round(second[0][0] - cut_end) if second else None,
        "second_answer": "".join(
            e[2] for e in ear.between("said", max(boundary or 1e12, cut_at))
        ).strip()[:120],
    }


async def main(trials: int, kinds: list[str], proactive: list[bool], handlings: list[str]) -> None:
    rows: list[dict[str, Any]] = []
    for handling in handlings:
        for p in proactive:
            for kind in kinds:
                for i in range(trials):
                    try:
                        row = await trial(i, kind, handling, p)
                    except Exception as exc:  # a refused setting is a finding
                        row = {"kind": kind, "handling": handling, "proactive": p}
                        row["error"] = f"{type(exc).__name__}: {exc}"[:300]
                    print(json.dumps(row), flush=True)
                    rows.append(row)
    print("saved", save("h_second_opinion", {"model": MODEL, "trials": rows}, "live"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--trials", type=int, default=2)
    parser.add_argument("--only", nargs="+", default=["words", "babble", "aside"])
    parser.add_argument("--proactive", choices=["off", "on", "both"], default="both")
    parser.add_argument(
        "--handling", nargs="+", default=["NO_INTERRUPTION", "START_OF_ACTIVITY_INTERRUPTS"]
    )
    args = parser.parse_args()
    asked = {"off": [False], "on": [True], "both": [False, True]}[args.proactive]
    asyncio.run(main(args.trials, args.only, asked, args.handling))
