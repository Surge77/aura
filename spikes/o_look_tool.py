"""Spike O: how does a picture reach the model when it asks for one itself (ADR-0041)?

A picture inside a tool result is too blurred to read (ADR-0029). Three ways around it, each asked
about the made-up screens of bench/deictic.py:

    before   the picture as part of the user's turn, then the result that says it is there
    after    the result, and right after it the picture as a turn of its own
    silent   the same, with a result the model is not to answer

Run: uv run python spikes/o_look_tool.py
"""

from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path
from typing import Any

sys.path.append(str(Path(__file__).parent.parent / "bench"))

from common import MODEL, save

import deictic
from jarvis.voice.base import AudioOut, Reply, SaidText, ToolCall, TurnComplete, Usage
from jarvis.voice.gemini_live import GeminiLiveBackend, LiveSettings

TOLD = """You are Jarvis, a voice assistant on the user's PC. Speak briefly: one to three sentences.
You see the user's screen only when you call look_at_screen. Call it whenever they ask about it, or
about "this", "here" or "that error". Then answer from what is in the picture."""
LOOK: dict[str, Any] = {
    "name": "look_at_screen",
    "description": "Take one picture of the user's screen.",
    "parameters": {"type": "object", "properties": {}},
}
THERE = {"output": "The picture is in the conversation now. Answer the user from it."}
NAMES = ("error", "limit", "why-fails", "cheapest", "small-print", "table")
WAYS = ("before", "after", "silent")


async def ask(case: deictic.Case, way: str) -> dict[str, Any]:
    backend = GeminiLiveBackend([LOOK], LiveSettings(system_instruction=lambda: TOLD))
    picture = deictic.picture(case.screen)
    assert picture is not None
    said, calls, prompts, answers = "", 0, list[int](), 0
    first_s: float | None = None
    try:
        await backend.connect()
    except OSError:  # the line was down for a moment
        await backend.connect()
    started = time.monotonic()
    await backend.send_text(case.asks)
    try:
        async with asyncio.timeout(25):
            async for event in backend.events():
                if isinstance(event, ToolCall):
                    calls += 1
                    if way == "before":
                        await backend.send_picture(picture)
                    how = Reply.SILENT if way == "silent" else Reply.FINAL
                    await backend.send_tool_result(event.call_id, event.name, THERE, how)
                    if way != "before":
                        await backend.send_picture(picture, answer=True)
                elif isinstance(event, SaidText):
                    said += event.text
                elif isinstance(event, AudioOut) and first_s is None:
                    first_s = round(time.monotonic() - started, 2)
                elif isinstance(event, Usage):
                    prompts.append(event.prompt_tokens)
                elif isinstance(event, TurnComplete) and said:
                    answers += 1
                    if way == "before" or answers == 2:
                        break
    except TimeoutError:
        pass
    finally:
        await backend.close()
    ok = deictic.right(case, said)
    return {
        "way": way, "case": case.name, "ok": ok, "calls": calls, "answers": answers,
        "first_sound_s": first_s, "prompt_tokens": prompts, "said": said,
    }  # fmt: skip


async def main() -> None:
    cases = [case for case in deictic.CASES if case.name in NAMES]
    rows: list[dict[str, Any]] = []

    async def one_way(way: str) -> None:
        for case in cases:
            rows.append(row := await ask(case, way))
            print("ok " if row["ok"] else "BAD", row, flush=True)

    await asyncio.gather(*(one_way(way) for way in WAYS))
    for way in WAYS:
        mine = [row for row in rows if row["way"] == way]
        print(way, sum(row["ok"] for row in mine), "of", len(mine))
    print("saved", save("o_look_tool", {"model": MODEL, "trials": rows}, "live"))


if __name__ == "__main__":
    asyncio.run(main())
