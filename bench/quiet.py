"""Quiet questions, with and without the second try (ADR-0026), through the whole voice loop.

The simulated laptop room, the voice turned down until the server often makes nothing of it. The
same questions at the same volumes, with the second try and without it, in turns. One question at
a time: the free quota does not cover more.

Run: uv run python bench/quiet.py
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

import numpy as np

from jarvis.session import second_try
from jarvis.trace import Trace
from rig import RESULTS, Bench, recordings, until
from room import LAPTOP

VOLUMES = (0.3, 0.5)  # of the user's usual level in this room
QUESTIONS = {28: "mutable", 30: "async", 33: "manag", 38: "process", 44: "socket", 46: "flaky"}
NORMAL = second_try.MAX_APOLOGIES


async def captions_end(bench: Bench) -> None:
    """They come after the first audio: wait until no more do for a second, 8 s at most."""
    seen = -1
    for _ in range(8):
        if 0 < len(bench.captions.jarvis) == seen:
            return
        seen = len(bench.captions.jarvis)
        await asyncio.sleep(1)


async def ask(bench: Bench, speech: Any, word: str) -> dict[str, Any]:
    await bench.ready()
    start, link = len(bench.trace.records), bench.session.link.generation
    bench.captions.jarvis.clear()
    bench.room.say(speech)
    if not await until(lambda: bench.seen("end_turn", start), 8):
        return {"verdict": "not detected"}
    if await until(lambda: bench.seen("first_audio", start), 6):
        await captions_end(bench)
    said = "".join(bench.captions.jarvis).strip()
    times = {r["event"]: r["ms"] for r in reversed(bench.trace.records[start:])}
    if bench.session.link.generation != link:
        verdict = "connection lost"
    elif not said:
        verdict = "silent"
    elif word in said.lower():
        verdict = "answered"
    else:
        verdict = "asked to repeat" if "catch that" in said.lower() else "something else"
    row: dict[str, Any] = {"verdict": verdict, "said": said[:120]}
    if "first_audio" in times:
        row["answer_ms"] = round(times["first_audio"] - times["end_turn"])
    return row


async def main() -> None:
    speech = recordings("utterances")
    bench = Bench(LAPTOP, Trace())
    talk = asyncio.create_task(bench.talk.run())
    await bench.session.start()
    rows: list[dict[str, Any]] = []
    try:
        for volume in VOLUMES:
            for n, word in QUESTIONS.items():
                for on in (True, False):
                    second_try.MAX_APOLOGIES = NORMAL if on else 0
                    quiet = (speech[n - 1] * volume).astype(np.int16)
                    row = {"volume": volume, "question": n, "second_try": on}
                    rows.append(row | await ask(bench, quiet, word))
                    print(rows[-1], flush=True)
                    bench.session.hush()
                    await bench.fresh()
    finally:
        talk.cancel()
        await asyncio.gather(talk, return_exceptions=True)
        await bench.session.close()
        path = RESULTS / f"quiet.laptop.{time.strftime('%Y%m%dT%H%M%S')}.json"
        path.write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8", newline="\n")
    for on in (True, False):
        count: dict[str, int] = {}
        for row in rows:
            if row["second_try"] is on:
                count[row["verdict"]] = count.get(row["verdict"], 0) + 1
        print("with a second try" if on else "without", count)


if __name__ == "__main__":
    asyncio.run(main())
