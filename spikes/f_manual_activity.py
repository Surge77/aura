"""Spike F: does gemini-4-live take the client's word for when the user talks?

M1's out-loud bench (laptop speaker, real mic) found the server missed 7 of 10 spoken
interruptions: it neither sent `interrupted` nor transcribed the user, and dropped the speech once
its own turn ended. This spike turns server-side activity detection off and sends
`activity_start` / `activity_end` instead, then interrupts each answer two ways:

- mid: 1 s after the answer's first audio, while the server may still be generating;
- tail: after `turn_complete`, while a client would still be playing the queued answer.

For each it records: answer latency (activity_end -> first audio), whether `interrupted` came and
how fast, whether the interruption was transcribed, and whether it was answered.

Run: uv run python spikes/f_manual_activity.py [--trials 3]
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

from common import MODEL, RESULTS, base_config, client
from google.genai import types

CHUNK = 640  # 20 ms at 16 kHz, 16-bit
UTTERANCES = Path(__file__).parent.parent / "bench" / "utterances"
QUESTIONS = [41, 44, 47, 38, 35, 32]  # general questions with answers of a few sentences
CUTS = [50, 49, 48, 46, 45, 43]


def pcm(n: int) -> bytes:
    with wave.open(str(UTTERANCES / f"{n:02d}.wav")) as f:
        return f.readframes(f.getnframes())


class Listener:
    def __init__(self, session: Any) -> None:
        self.session = session
        self.events: list[tuple[float, str, str]] = []
        self.t0 = time.perf_counter()

    def ms(self) -> float:
        return (time.perf_counter() - self.t0) * 1000

    async def run(self) -> None:
        while True:
            async for msg in self.session.receive():
                sc = msg.server_content
                if sc is None:
                    continue
                if sc.model_turn and any(p.inline_data for p in sc.model_turn.parts or []):
                    self.events.append((self.ms(), "audio", ""))
                if sc.input_transcription and sc.input_transcription.text:
                    self.events.append((self.ms(), "heard", sc.input_transcription.text))
                if sc.output_transcription and sc.output_transcription.text:
                    self.events.append((self.ms(), "said", sc.output_transcription.text))
                if sc.interrupted:
                    self.events.append((self.ms(), "interrupted", ""))
                if sc.turn_complete:
                    self.events.append((self.ms(), "turn_complete", ""))

    def since(self, t: float) -> list[tuple[float, str, str]]:
        return [e for e in self.events if e[0] >= t]

    async def wait_for(self, kind: str, after: float, seconds: float = 20) -> float | None:
        end = time.perf_counter() + seconds
        while time.perf_counter() < end:
            for e in self.since(after):
                if e[1] == kind:
                    return e[0]
            await asyncio.sleep(0.01)
        return None


async def speak(session: Any, audio: bytes, burst_s: float = 0.0) -> None:
    """Real time, as a microphone would; `burst_s` of it at once, as Jarvis sends held speech."""
    await session.send_realtime_input(activity_start=types.ActivityStart())
    burst = int(burst_s * 16_000) * 2
    for i in range(0, len(audio), CHUNK):
        await session.send_realtime_input(
            audio=types.Blob(data=audio[i : i + CHUNK], mime_type="audio/pcm;rate=16000")
        )
        if i >= burst:
            await asyncio.sleep(0.02)
    await session.send_realtime_input(activity_end=types.ActivityEnd())


BURST_S = 0.0


async def trial(question: int, cut: int, mode: str) -> dict[str, Any]:
    config = base_config(
        realtime_input_config=types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(disabled=True)
        )
    )
    async with client().aio.live.connect(model=MODEL, config=config) as session:
        ear = Listener(session)
        task = asyncio.create_task(ear.run())
        try:
            await speak(session, pcm(question))
            ended = ear.ms()
            first = await ear.wait_for("audio", ended)
            if mode == "mid":
                await asyncio.sleep(1.0)
            else:
                await ear.wait_for("turn_complete", ended, 30)
            cut_at = ear.ms()
            before = [e for e in ear.since(ended) if e[0] < cut_at]
            done_before_cut = any(e[1] == "turn_complete" for e in before)
            await speak(session, pcm(cut), BURST_S)
            cut_end = ear.ms()
            interrupted = next((e[0] for e in ear.since(cut_at) if e[1] == "interrupted"), None)
            answer = await ear.wait_for("audio", cut_end, 15)
            await ear.wait_for("turn_complete", cut_end, 30)
            heard = "".join(e[2] for e in ear.since(cut_at) if e[1] == "heard").strip()
            said = "".join(e[2] for e in ear.since(cut_end) if e[1] == "said").strip()
        finally:
            task.cancel()
    return {
        "mode": mode,
        "burst_s": BURST_S,
        "question": question,
        "cut": cut,
        "answer_ms": round(first - ended, 1) if first else None,
        "generation_done_before_cut": done_before_cut,
        "interrupted_after_ms": round(interrupted - cut_at, 1) if interrupted else None,
        "cut_heard": heard,
        "cut_answer_ms": round(answer - cut_end, 1) if answer else None,
        "cut_answered": said[:80],
    }


async def main(trials: int) -> None:
    results: list[dict[str, Any]] = []
    for i in range(trials):
        for mode in ("mid", "tail"):
            r = await trial(QUESTIONS[i % 6], CUTS[(2 * i + (mode == "tail")) % 6], mode)
            print(json.dumps(r), flush=True)
            results.append(r)
    path = RESULTS / f"f_manual_activity.{time.strftime('%Y%m%dT%H%M%S')}.json"
    path.write_text(json.dumps({"model": MODEL, "trials": results}, indent=2), encoding="utf-8")
    print("saved", path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--burst", type=float, default=0.0, help="seconds of a cut sent at once")
    args = parser.parse_args()
    BURST_S = args.burst
    asyncio.run(main(args.trials))
