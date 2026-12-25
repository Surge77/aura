"""Interrupting Jarvis by voice: is what the user said answered, and who else stops it?

Jarvis answers a question; one second in, the user talks over it with another. The new question
counts as understood if the answer that follows contains a word only an answer to it would. With
`--people`, others hold a conversation in the room throughout, that many dB quieter than the user;
every time they stop Jarvis is counted, and whether it picked its answer up again. With
`--only-user`, Jarvis has been taught the user's voice first; the user is then one voice, and the
others another. `--voices FOLDER` lets real people talk in the room (as in bench/voices.py).

Rebuild the recordings first: uv run python bench/make_utterances.py
Run: uv run python bench/interruptions.py [--room laptop] [--people 12] [--count 10]
`--room real-speakers` does it out loud; then Jarvis's words are not written to the results.

Writes bench/results/interruptions.<room>.<time>.json and the trace next to it (timings only).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from jarvis.latency import stats
from jarvis.session.ports import State
from jarvis.trace import Record, Trace
from jarvis.voice.gemini_live import MODEL
from rig import ANSWER_TIMEOUT_S, RESULTS, ROOMS, Bench, recordings, until
from voices import everybody, taught

# Lines of utterances.txt: a question with a long answer, the one that cuts it off, and words that
# show the second was understood.
TRIALS: tuple[tuple[int, int, tuple[str, ...]], ...] = (
    (27, 46, ("flaky", "intermittent", "inconsistent")),
    (28, 48, ("interpreter", "bytecode")),
    (30, 47, ("bisect", "binary search")),
    (34, 43, ("dataclass", "data class", "boilerplate")),
    (33, 35, ("echo", "microphone", "speaker")),
    (44, 32, ("logarithm", "log n", "o of log")),
    (38, 42, ("too many", "rate limit")),
    (37, 36, ("uv", "venv", "virtual environment")),
    (41, 29, ("reset", "soft")),
    (39, 45, ("delay", "latency")),
)
TAUGHT = (1, 3, 5, 7, 9, 11)  # lines that teach Jarvis the voice: none of them is asked
USER_TAIL_MS = 1000  # Jarvis may still be deciding this long after the user's last word


async def interrupt(bench: Bench, question: Any, cut: Any, words: Sequence[str]) -> dict[str, Any]:
    records, start = bench.trace.records, len(bench.trace.records)
    bench.captions.jarvis.clear()
    bench.room.say(question)
    if not await until(lambda: bench.seen("first_sound", start), 30):
        return {"skipped": "no answer to interrupt"}
    await asyncio.sleep(1.0)
    if bench.session.state is not State.SPEAKING:
        return {"skipped": "the answer was over, or already interrupted"}
    began = len(records)
    bench.trace.mark("barge_in")
    bench.room.say(cut)
    await until(lambda: bench.seen("speech_end", began), 15)
    ended = len(records)
    bench.captions.jarvis.clear()
    await until(lambda: bench.seen("first_sound", ended), 8)
    await until(bench.at_rest, ANSWER_TIMEOUT_S)
    said = "".join(bench.captions.jarvis)
    return {
        "stopped": any(r["event"] == "barge_in_confirmed" for r in records[began:]),
        "understood": any(word in said.lower() for word in words),
        "to_answer_ms": _between(records[began:], "speech_end", "first_sound"),
        "said": said.strip(),
    }


def _between(records: Sequence[Record], first: str, then: str) -> float | None:
    start = next((r["ms"] for r in records if r["event"] == first), None)
    if start is None:
        return None
    after = (r["ms"] for r in records if r["event"] == then and r["ms"] > start)
    end = next(after, None)
    return None if end is None else round(end - start, 1)


def stops_by_others(records: Sequence[Record]) -> dict[str, int]:
    """Confirmed barge-ins while the user was silent, and those Jarvis spoke again after."""
    stops = resumed = 0
    user_until = float("-inf")
    waiting = False
    for record in records:
        ms, event = record["ms"], record["event"]
        if event == "barge_in":
            user_until = float("inf")
        elif event == "speech_end":
            user_until = ms + USER_TAIL_MS
            waiting = False
        elif event == "barge_in_confirmed" and ms > user_until:
            stops += not waiting
            waiting = True
        elif event == "first_sound" and waiting:
            resumed += 1
            waiting = False
    return {"stops": stops, "spoke_again": resumed}


async def run(args: argparse.Namespace, trace: Trace, result: dict[str, Any]) -> None:
    speech = recordings("one_voice" if args.one_voice or args.only_user else "utterances")
    whose = taught([speech[line - 1] for line in TAUGHT]) if args.only_user else None
    acoustics = ROOMS[args.room]
    if args.people is not None:
        if acoustics is None:
            raise ValueError("--people needs a simulated room")
        acoustics = replace(acoustics, people=acoustics.user * 10 ** (-args.people / 20))
    chatter: Sequence[Any] = ()
    if args.people is not None:
        chatter = recordings("chatter")[1::2]  # the lines of the second voice
        if args.voices:
            chatter = [clip for clips in everybody(args.voices).values() for clip in clips[:3]]
    bench = Bench(acoustics, trace, chatter, whose)
    task = asyncio.create_task(bench.talk.run())
    await bench.session.start()
    trials: list[dict[str, Any]] = []
    try:
        for question, cut, words in TRIALS[: args.count]:
            await bench.fresh()
            await bench.ready()
            trial = await interrupt(bench, speech[question - 1], speech[cut - 1], words)
            print(f"{question}->{cut}: {trial}", flush=True)
            if args.room == "real-speakers":
                trial.pop("said", None)
            trials.append({"question": question, "cut": cut} | trial)
    finally:
        done = [t for t in trials if "skipped" not in t]
        result |= {
            "interruptions": len(done),
            "skipped": len(trials) - len(done),
            "stopped": sum(t["stopped"] for t in done),
            "understood": sum(t["understood"] for t in done),
            "to_answer_ms": stats([t["to_answer_ms"] for t in done]),
            "by_others": stops_by_others(trace.records),
            "trials": trials,
        }
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await bench.session.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--room", choices=ROOMS, default="laptop")
    parser.add_argument("--people", type=float, metavar="DB", help="how much quieter they are")
    parser.add_argument("--voices", type=Path, help="recordings of the people")
    parser.add_argument("--one-voice", action="store_true", help="the user is always the same")
    parser.add_argument("--only-user", action="store_true", help="and Jarvis knows that voice")
    parser.add_argument("--count", type=int, default=len(TRIALS))
    args = parser.parse_args()
    room = args.room if args.people is None else f"{args.room}-people-{args.people:g}"
    room += "-real" * bool(args.voices) + "-only-user" * args.only_user
    name = f"interruptions.{room}.{time.strftime('%Y%m%dT%H%M%S')}"
    RESULTS.mkdir(exist_ok=True)
    trace = Trace(RESULTS / f"{name}.trace.jsonl")
    result: dict[str, Any] = {"model": MODEL, "room": args.room, "people_db_below": args.people}
    result |= {"one_voice": args.one_voice or args.only_user, "only_user": args.only_user}
    try:
        asyncio.run(run(args, trace, result))
    except Exception as exc:  # the failure is the finding, with everything measured before it
        result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        trace.close()
    path = RESULTS / f"{name}.json"
    path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: v for k, v in result.items() if k != "trials"}, indent=2))
    print(f"\nsaved {path}")


if __name__ == "__main__":
    main()
