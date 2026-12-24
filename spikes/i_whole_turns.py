"""Spike I: an interruption sent as one complete turn, and what to tell the model about it.

Spike H and the out-loud runs showed that gemini-4-live is a poor listener while it answers: it
only stops for live audio it can make words of, and the echo canceller damages the first words. A
complete turn (`send_client_content` with the recording in it) always stops the answer. That
leaves telling the user from somebody else in the room to the model, and it depends on the note
sent along. One second into an answer, one of these is sent:

- user: a question, with somebody else talking at the same time, 9 dB quieter;
- people: only the somebody else.

with one of the notes: none; soft (what the user had heard, "if this is not meant for you, go on
from there"); shipped (`jarvis.session.interruption`). Right means the new question is answered, or
the old answer goes on. The sound is the bench's laptop room, without the echo canceller.

Run: uv run python spikes/i_whole_turns.py [--count 8] [--notes none soft shipped]
Needs the bench's recordings (uv run python bench/make_utterances.py).
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parents[1] / "bench"))

import numpy as np
from common import MODEL, base_config, client, save
from google.genai import types
from h_second_opinion import Listener

from interruptions import TRIALS
from jarvis.prompt import SYSTEM_INSTRUCTION
from jarvis.session.interruption import note_for
from rig import recordings
from room import LAPTOP, MIC, Sound, impulse, rumble

QUESTIONS = (
    ("What is a websocket?", ("connection", "client", "server", "real-time", "duplex")),
    ("What is the difference between a process and a thread?", ("memory", "thread", "process")),
)
PEOPLE_DB = -9.0
LEAD_S = 0.8


def note(kind: str, heard: str) -> str | None:
    if kind == "none":
        return None
    if kind == "soft":
        return (
            f'[The user had heard this much of your answer: "{heard}". '
            "If this is not meant for you, go on from there.]"
        )
    return note_for(heard)


def in_the_room(user: Any | None, other: Any, seed: int) -> bytes:
    """What the microphone hears of one or both, as 16 kHz PCM."""
    rng = np.random.default_rng(seed)
    hum = rumble(LAPTOP.hum)
    near, far = Sound(impulse(LAPTOP, 2)), Sound(impulse(LAPTOP, 3, direct=0.5))
    own = np.zeros(0) if user is None else np.pad(user * LAPTOP.user, (round(LEAD_S * 16_000), 0))
    theirs = other * LAPTOP.user * 10 ** (PEOPLE_DB / 20)
    samples = (len(theirs) if user is None else len(own)) + 6400
    frames: list[Any] = []
    for at in range(0, samples, MIC):
        block, chat = own[at : at + MIC], theirs[at : at + MIC]
        frame = rng.normal(0, LAPTOP.noise, MIC) + hum[at % (len(hum) - MIC) :][:MIC]
        frame += near.through(np.pad(block, (0, MIC - len(block))))
        frame += far.through(np.pad(chat, (0, MIC - len(chat))))
        frames.append(frame)
    return np.clip(np.concatenate(frames), -32768, 32767).astype(np.int16).tobytes()


async def trial(kind: str, pcm: bytes, words: tuple[str, ...] | None, index: int) -> dict[str, Any]:
    config = base_config(
        system_instruction=SYSTEM_INSTRUCTION,
        realtime_input_config=types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(disabled=True)
        ),
    )
    question, topic = QUESTIONS[index % len(QUESTIONS)]
    async with client().aio.live.connect(model=MODEL, config=config) as session:
        ear = Listener(session)
        task = asyncio.create_task(ear.run())
        asked = types.Content(role="user", parts=[types.Part(text=question)])
        await session.send_client_content(turns=asked, turn_complete=True)
        await ear.wait_for("audio", 0, 6)
        await asyncio.sleep(1.3)
        heard = "".join(e[2] for e in ear.between("said", 0)).strip()
        await asyncio.sleep(1.2)  # generated while the user talks, never played
        sent = ear.ms()
        parts = [types.Part(inline_data=types.Blob(data=pcm, mime_type="audio/pcm;rate=16000"))]
        if text := note(kind, heard):
            parts.append(types.Part(text=text))
        turn = types.Content(role="user", parts=parts)
        await session.send_client_content(turns=turn, turn_complete=True)
        await asyncio.sleep(4.2)
        task.cancel()
    stopped = ear.between("interrupted", sent)
    after = stopped[0][0] if stopped else sent
    said = "".join(e[2] for e in ear.between("said", after)).strip()
    audio = ear.between("audio", after)
    return {
        "note": kind,
        "who": "people" if words is None else "user",
        "stopped_ms": round(stopped[0][0] - sent) if stopped else None,
        "answer_ms": round(audio[0][0] - sent) if audio else None,
        "right": any(word in said.lower() for word in words or topic),
        "said": said,
    }


async def run(args: argparse.Namespace) -> list[dict[str, Any]]:
    speech, chatter = recordings("utterances"), recordings("chatter")
    cases: list[tuple[bytes, tuple[str, ...] | None]] = []
    for i in range(args.count):
        _, cut, words = TRIALS[i % len(TRIALS)]
        other = chatter[i % len(chatter)].astype(np.float64)
        cases += [
            (in_the_room(speech[cut - 1], other, i), words),
            (in_the_room(None, other, i), None),
        ]
    gate = asyncio.Semaphore(4)  # the free tier's tokens per minute

    async def one(kind: str, i: int) -> dict[str, Any]:
        async with gate:
            return await trial(kind, *cases[i], i // 2)

    return await asyncio.gather(*[one(k, i) for k in args.notes for i in range(len(cases))])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=8)
    parser.add_argument("--notes", nargs="+", default=["none", "soft", "shipped"])
    args = parser.parse_args()
    trials = asyncio.run(run(args))
    summary: dict[str, str] = {}
    for kind in args.notes:
        for who in ("user", "people"):
            mine = [t["right"] for t in trials if t["note"] == kind and t["who"] == who]
            summary[f"{kind}, {who}"] = f"{sum(mine)} of {len(mine)} right"
    print(summary)
    result = {"model": MODEL, "summary": summary, "trials": trials}
    print("saved", save("i_whole_turns", result, "live"))


if __name__ == "__main__":
    main()
