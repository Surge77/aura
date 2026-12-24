"""The latency bench: 50 recorded questions through the whole voice loop, against gemini-4-live.

The trace marks the true end of each recording, so the numbers start where the user stops talking.
Then Jarvis is interrupted by voice a few times, to time how fast it goes quiet; whether it also
understood is `interruptions.py`. The rooms are described in `rig.py`.

Rebuild the recordings first: uv run python bench/make_utterances.py
Run: uv run python bench/latency.py [--room speakers] [--count 50] [--barge-ins 10]
`--room real-speakers` plays the questions out loud. Keep the room quiet.

Writes bench/results/latency.<room>.<time>.json and the trace next to it (timings only).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from typing import Any

from jarvis.latency import stats, summary
from jarvis.session.ports import State
from jarvis.trace import Record, Trace
from jarvis.voice.gemini_live import MODEL
from rig import ANSWER_TIMEOUT_S, RESULTS, ROOMS, Bench, recordings, until
from room import Samples

FRESH_EVERY = 10  # a new conversation every N questions keeps the prompt, and the quota, small


async def ask(bench: Bench, speech: Samples) -> dict[str, Any]:
    start = len(bench.trace.records)
    bench.room.say(speech)
    answered = await until(lambda: bench.seen("end_turn", start), 15) and await until(
        bench.at_rest, ANSWER_TIMEOUT_S
    )
    if not answered:
        bench.trace.mark("timeout")
        bench.session.hush()
    return turn_numbers(bench.trace.records[start:])


async def barge_in(bench: Bench, question: Samples, cut: Samples) -> bool:
    start = len(bench.trace.records)
    bench.room.say(question)
    if not await until(lambda: bench.seen("first_sound", start), 30):
        return False
    await asyncio.sleep(1.0)
    if bench.session.state is not State.SPEAKING:
        return False  # the answer was over too soon to interrupt
    bench.trace.mark("barge_in")
    bench.room.say(cut)
    stopped = await until(lambda: bench.session.state is not State.SPEAKING, 8)
    # The interruption gets its own answer.
    if not await until(bench.at_rest, ANSWER_TIMEOUT_S):
        bench.trace.mark("timeout")
        bench.session.hush()
    return stopped


def turn_numbers(records: list[Record]) -> dict[str, Any]:
    result = summary(records)
    tools = [r["name"] for r in records if r["event"] == "tool_call"]
    first: dict[str, Any] = {}
    for key in ("to_first_audio_ms", "to_first_sound_ms"):
        value = result[key]
        first[key] = value["p50"] if isinstance(value, dict) else None
    return first | {"tools": tools, "timeout": any(r["event"] == "timeout" for r in records)}


async def run(args: argparse.Namespace, trace: Trace, result: dict[str, Any]) -> None:
    speech = recordings("utterances")
    bench = Bench(ROOMS[args.room], trace)
    task = asyncio.create_task(bench.talk.run())
    await bench.session.start()
    try:
        trace.mark("phase", name="latency")
        per_turn: list[dict[str, Any]] = []
        for i, utterance in enumerate(speech[: args.count]):
            if i and i % FRESH_EVERY == 0:
                await bench.fresh()
            await bench.ready()
            per_turn.append(numbers := await ask(bench, utterance))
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
            timed = await barge_in(bench, speech[j], speech[-1 - j])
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
    parser.add_argument("--room", choices=ROOMS, default="headphones")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--barge-ins", type=int, default=10)
    args = parser.parse_args()
    stamp = time.strftime("%Y%m%dT%H%M%S")
    RESULTS.mkdir(exist_ok=True)
    trace_path = RESULTS / f"latency.{args.room}.{stamp}.trace.jsonl"
    trace = Trace(trace_path)
    result: dict[str, Any] = {
        "model": MODEL,
        "room": args.room,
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
    path = RESULTS / f"latency.{args.room}.{stamp}.json"
    path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "per_turn"}, indent=2))
    print(f"\nsaved {path}")


if __name__ == "__main__":
    main()
