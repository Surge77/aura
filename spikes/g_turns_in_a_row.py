"""Spike G: are client-marked turns answered reliably over a long conversation?

The third out-loud bench run of ADR-0022 left 13 of 50 questions unanswered: the turn was sent
(activity_start, audio, activity_end) and the server sent nothing back, not even a transcript.
Spike F never missed, but used two turns per connection and no tools or system prompt. This one
drives Jarvis's own backend (full config) through N recorded questions on one connection, audio at
real time, and records per turn: transcript, first audio, turn_complete.

Run: uv run python spikes/g_turns_in_a_row.py [--first 26] [--count 20] [--gap 1.0] [--tail 0.0]
--tail sends that many seconds of silence after each question before activity_end.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
import wave
from pathlib import Path
from typing import Any

from common import RESULTS

from jarvis.policy import Policy
from jarvis.prompt import SYSTEM_INSTRUCTION
from jarvis.toolbox import read_only_tools
from jarvis.voice.base import AudioOut, HeardText, TurnComplete
from jarvis.voice.gemini_live import GeminiLiveBackend, LiveSettings

UTTERANCES = Path(__file__).parent.parent / "bench" / "utterances"
CHUNK = 1024  # 32 ms, as Ears sends


def pcm(n: int) -> bytes:
    with wave.open(str(UTTERANCES / f"{n:02d}.wav")) as f:
        return f.readframes(f.getnframes())


async def main(first: int, count: int, gap: float, tail: float) -> None:
    registry = read_only_tools(Policy(Path(__file__).parent.parent))
    live = GeminiLiveBackend(
        registry.declarations(), LiveSettings(system_instruction=lambda: SYSTEM_INSTRUCTION)
    )
    await live.connect()
    events: list[tuple[float, str]] = []
    t0 = time.perf_counter()

    async def listen() -> None:
        async for event in live.events():
            now = (time.perf_counter() - t0) * 1000
            match event:
                case AudioOut():
                    events.append((now, "audio"))
                case HeardText():
                    events.append((now, "heard"))
                case TurnComplete():
                    events.append((now, "turn_complete"))
                case _:
                    pass

    task = asyncio.create_task(listen())
    results: list[dict[str, Any]] = []
    try:
        for n in range(first, first + count):
            audio = pcm(n) + bytes(int(tail * 16_000) * 2)
            for i in range(0, len(audio), CHUNK):
                await live.send_audio(audio[i : i + CHUNK])
                await asyncio.sleep(0.032)
            await live.end_turn()
            ended = (time.perf_counter() - t0) * 1000
            deadline = time.perf_counter() + 25
            while time.perf_counter() < deadline:
                done = [e for e in events if e[0] >= ended and e[1] == "audio"]
                if done and any(e[1] == "turn_complete" for e in events if e[0] > done[0][0]):
                    break
                await asyncio.sleep(0.05)
            after = [e for e in events if e[0] >= ended - 3000]
            first = next((e[0] for e in after if e[1] == "audio" and e[0] >= ended), None)
            row = {
                "n": n,
                "heard": any(e[1] == "heard" for e in after),
                "answer_ms": round(first - ended) if first else None,
            }
            print(json.dumps(row), flush=True)
            results.append(row)
            await asyncio.sleep(gap)
    finally:
        task.cancel()
        await live.close()
    missed = sum(r["answer_ms"] is None for r in results)
    print(f"unanswered {missed} of {len(results)}")
    path = RESULTS / f"g_turns_in_a_row.{time.strftime('%Y%m%dT%H%M%S')}.json"
    summary = {"gap_s": gap, "tail_s": tail, "unanswered": missed, "turns": results}
    path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("saved", path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--first", type=int, default=26, help="26-50 need no tools")
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--gap", type=float, default=1.0)
    parser.add_argument("--tail", type=float, default=0.0)
    args = parser.parse_args()
    asyncio.run(main(args.first, args.count, args.gap, args.tail))
