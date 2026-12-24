"""Does a conversation outlive its connection? One is documented to end after ten minutes.

The real session, tools and model; the questions in text (ADR-0009). Jarvis is told a word, then
asked something small every 40 seconds: a connection nobody uses is renewed early, and would never
get that old. The moment the service has ended it, Jarvis is asked for the word. It has to know it,
and nothing may tell the user that something happened. If the service does not end it in time, the
bench closes it and has somebody else resume the conversation first. The service then refuses
Jarvis, as it does after a network failure that it has not noticed itself.

Run: uv run python bench/long_session.py [--minutes 40]
Writes bench/results/long_session.text.<time>.json.
"""

from __future__ import annotations

import argparse
import asyncio
import itertools
import json
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
sys.path[:0] = [str(HERE), str(HERE.parent / "tests")]

from deictic import Backend
from fake_pc import FakePc
from helpers import RecordingObserver, RecordingSpeaker
from jarvis.gate import Gate
from jarvis.session.events import LinkState
from jarvis.session.orchestrator import Session
from jarvis.toolbox import Desk
from jarvis.voice.gemini_live import MODEL
from text_rig import connected, settle, until

WORD = "marigold"
TELLS = f"The word for today is {WORD}. Just say okay."
ASKS = "What was the word for today?"
SMALL = (
    "What is seven times eight?",
    "Which month comes after March?",
    "How many files are in the main folder of this project?",
    "What is the opposite of cold?",
)
EVERY_S = 40.0


class Contested(Backend):
    """Once `taken`, somebody else has resumed the conversation before Jarvis does."""

    def __init__(self, declarations: list[dict[str, Any]], project: str) -> None:
        super().__init__(declarations, project)
        self.other = Backend(declarations, project)
        self.taken = False

    async def connect(self, resume_handle: str | None = None) -> None:
        if self.taken and resume_handle:
            self.taken = False
            await self.other.connect(resume_handle)
        await super().connect(resume_handle)


async def ask(
    session: Session, speaker: RecordingSpeaker, observer: RecordingObserver, text: str
) -> dict[str, Any]:
    heard, said, began = len(speaker.played), len(observer.captions), time.monotonic()
    first: list[float] = []

    async def listen() -> None:
        await until(lambda: len(speaker.played) > heard)
        first.append(round(time.monotonic() - began, 2))

    listening = asyncio.create_task(listen())
    try:
        await session.ask(text)
        await settle(session, speaker)
    finally:
        listening.cancel()
    answer = "".join(words for who, words in observer.captions[said:] if who == "jarvis").strip()
    return {"asked": text, "first_sound_s": first[0] if first else None, "said": answer}


async def converse(home: Path, at_most_s: float) -> dict[str, Any]:
    speaker, observer = RecordingSpeaker(), RecordingObserver()
    root = HERE / "repos" / "shop"
    desk = Desk(root, FakePc(home), lambda _: None, notes=home / "n.md", projects=home / "p.txt")
    tools = desk.tools()
    backend = Contested(tools.declarations(), root.name)
    session = Session(backend, tools, Gate(desk.policy), speaker, observer=observer)
    link, rows = session.link, list[dict[str, Any]]()
    ended_s, cut = 0, False
    try:
        await session.start()
        await connected(session)
        began, first = time.monotonic(), len(link.attempts)
        rows.append(await ask(session, speaker, observer, TELLS))
        small = itertools.cycle(SMALL)

        def ended() -> bool:
            return link.state is not LinkState.READY or len(link.attempts) > first

        while not ended() and time.monotonic() - began < at_most_s:
            asked = time.monotonic()
            await until(lambda asked=asked: ended() or time.monotonic() > asked + EVERY_S)
            if not ended():
                rows.append(await ask(session, speaker, observer, next(small)))
                print(f"{time.monotonic() - began:4.0f} s {rows[-1]}", flush=True)
        ended_s = round(time.monotonic() - began)
        if not ended():
            cut = backend.taken = True
            await backend.close()
            await until(ended)
        rows.append(await ask(session, speaker, observer, ASKS))
    finally:
        await session.close()
        await backend.other.close()
    return {
        "ended_after_s": ended_s,
        "cut_by_the_bench": cut,
        "connections": [
            {"why": a.reason, "resumed": a.resumed, "ms": a.ms, "ok": a.ok} for a in link.attempts
        ],
        "remembered": WORD in rows[-1]["said"].lower(),
        "notices": observer.notices,
        "turns": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minutes", type=float, default=40)
    at_most_s = parser.parse_args().minutes * 60
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
        result = {"model": MODEL} | asyncio.run(converse(Path(home), at_most_s))
    stamp = datetime.now().astimezone().strftime("%Y%m%dT%H%M%S")
    file = HERE / "results" / f"long_session.text.{stamp}.json"
    text = json.dumps(result, indent=1, ensure_ascii=False)
    file.write_text(text, encoding="utf-8", newline="\n")
    print(text, "\nsaved", file.name)


if __name__ == "__main__":
    main()
