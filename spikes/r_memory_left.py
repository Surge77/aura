"""Spike R: how much of a conversation is left after the service has compressed it? (ADR-0017)

The instructions and the tools have grown to nearly 10,000 tokens. If the service counts them among
the tokens it keeps, a target of 12,000 leaves next to nothing of what was said.

A typed conversation with everything `jarvis talk` has. Each turn tells Jarvis what is in one box,
with some 2,500 tokens of a made-up diary around it, until the prompt has shrunk once. Then it is
asked for the boxes, from the last one to the first.

Run: uv run python spikes/r_memory_left.py [--trigger 24000] [--target 12000]
"""

from __future__ import annotations

import argparse
import asyncio
import random
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Any

ROOT = Path(__file__).parents[1]
sys.path[:0] = [str(ROOT / "spikes"), str(ROOT / "bench"), str(ROOT / "tests")]

from common import save

from deictic import Backend
from fake_pc import FakePc
from helpers import RecordingObserver, RecordingSpeaker
from jarvis.gate import Gate
from jarvis.look import Eye
from jarvis.session.orchestrator import Session
from jarvis.toolbox import Desk
from jarvis.voice.gemini_live import MODEL
from text_rig import connected, settle

THINGS = [
    "scissors",
    "marbles",
    "candles",
    "batteries",
    "stamps",
    "buttons",
    "keys",
    "coins",
    "feathers",
    "shells",
    "ribbons",
    "nails",
    "postcards",
    "seeds",
    "magnets",
    "dice",
    "whistles",
    "thimbles",
    "corks",
    "chalk",
    "lenses",
    "beads",
    "pencils",
    "gloves",
    "spoons",
]
COLOURS = [
    "red",
    "blue",
    "green",
    "yellow",
    "white",
    "black",
    "purple",
    "orange",
    "grey",
    "brown",
    "pink",
    "silver",
    "golden",
    "striped",
    "dotted",
    "wooden",
    "glass",
    "paper",
    "metal",
    "round",
    "square",
    "tall",
    "flat",
    "tiny",
    "huge",
]
_WORDS = [
    "morning",
    "street",
    "rain",
    "bread",
    "window",
    "neighbour",
    "garden",
    "bicycle",
    "letter",
    "evening",
    "river",
    "market",
    "kitchen",
    "train",
    "music",
    "winter",
    "coffee",
    "bridge",
    "shop",
    "friend",
    "book",
    "table",
    "lamp",
    "walk",
]


def diary(seed: int, words: int = 900) -> str:
    rng = random.Random(seed)  # noqa: S311 - filler
    sentences = [
        "Then there was the " + " and the ".join(rng.sample(_WORDS, 3)) + "."
        for _ in range(words // 9)
    ]
    return " ".join(sentences)


async def ask(session: Session, speaker: Any, observer: Any, text: str) -> str:
    said = len(observer.captions)
    await session.ask(text)
    await settle(session, speaker)
    return "".join(words for who, words in observer.captions[said:] if who == "jarvis").strip()


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--trigger", type=int, default=24_000)
    parser.add_argument("--target", type=int, default=12_000)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        home, speaker, observer = Path(folder), RecordingSpeaker(), RecordingObserver()
        pc = FakePc(home)
        desk = Desk(
            ROOT / "bench" / "repos" / "shop",
            pc,
            lambda _: None,
            notes=home / "n.md",
            projects=home / "p.txt",
            timers=home / "t.json",
            eye=Eye(pc, None, print),  # type: ignore[arg-type]
            claude=[sys.executable],
        )
        tools = desk.tools()
        backend = Backend(tools.declarations(), "shop")
        backend._settings = replace(
            backend._settings,
            compression_trigger_tokens=args.trigger,
            compression_target_tokens=args.target,
        )
        session = Session(backend, tools, Gate(desk.policy), speaker, observer=observer)
        prompts: list[int] = []
        remembered: dict[str, bool] = {}
        told = 0
        try:
            await session.start()
            await connected(session)
            await ask(session, speaker, observer, "Hello. Just say hello.")
            prompts.append(backend.prompts[-1])
            for told, (colour, thing) in enumerate(zip(COLOURS, THINGS, strict=True), 1):
                text = (
                    f"In the {colour} box there are {thing}. Only say okay. My diary: {diary(told)}"
                )
                await ask(session, speaker, observer, text)
                prompts.append(backend.prompts[-1])
                print(told, prompts[-1], flush=True)
                if prompts[-1] < prompts[-2]:
                    break
            for back in range(min(told, 14)):
                colour, thing = COLOURS[told - 1 - back], THINGS[told - 1 - back]
                question = f"What is in the {colour} box? If you do not know any more, say so."
                answer = await ask(session, speaker, observer, question)
                remembered[f"{back} turns before"] = thing.rstrip("s") in answer.lower()
                print(back, thing, "|", answer[:90], flush=True)
        finally:
            await session.close()
            await desk.aclose()
    result = {
        "model": MODEL,
        "trigger": args.trigger,
        "target": args.target,
        "before_anything_was_said": prompts[0],
        "prompts": prompts,
        "remembered": remembered,
    }
    print("saved", save(f"r_memory_left.{args.trigger // 1000}k", result, "live"))


if __name__ == "__main__":
    asyncio.run(main())
