"""Spike K: what to do with a turn the server made nothing of.

A quiet question, streamed, gets no transcript and no answer. Is the same recording understood when
it is sent again as one whole turn, as it is (`again`) or made louder (`louder`), with a note? And
what does the note make of sounds that were no question: a click, room noise, others talking?

Run: uv run python spikes/k_not_caught.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any

import numpy as np
from google.genai import types

sys.path.insert(0, str(Path(__file__).parent.parent / "bench"))

from common import MODEL, base_config, client, save
from h_second_opinion import Listener

import room
from jarvis.prompt import SYSTEM_INSTRUCTION
from jarvis.session.second_try import NOTE
from rig import recordings

QUESTIONS = {  # line of utterances.txt -> a word only the right answer has
    27: "race",
    28: "tuple",
    30: "async",
    33: "manag",
    38: "thread",
    44: "websocket",
    45: "delay",
    46: "flaky",
}
LOUD = 3000.0  # RMS of the loudest tenth of a second


def at_the_microphone(speech: Any, gain: float, seed: int) -> Any:
    """Across the laptop's room, in its noise."""
    rng = np.random.default_rng(seed)
    sound = room.Sound(room.impulse(room.LAPTOP, 2))
    hum = room.rumble(room.LAPTOP.hum)
    speech = np.pad(speech * gain, (4800, 6400))
    blocks = [
        rng.normal(0, room.LAPTOP.noise, 160)
        + np.resize(hum, len(speech) + 160)[at : at + 160]
        + sound.through(speech[at : at + 160])
        for at in range(0, len(speech) - 159, 160)
    ]
    return np.concatenate(blocks)


def louder(heard: Any) -> Any:
    frames = heard[: len(heard) // 1600 * 1600].reshape(-1, 1600)
    return heard * min(30.0, LOUD / float(np.sqrt((frames**2).mean(axis=1)).max()))


def pcm(heard: Any) -> bytes:
    return np.clip(heard, -32768, 32767).astype(np.int16).tobytes()


async def trial(how: str, heard: Any) -> str:
    manual = types.RealtimeInputConfig(
        automatic_activity_detection=types.AutomaticActivityDetection(disabled=True)
    )
    config = base_config(system_instruction=SYSTEM_INSTRUCTION, realtime_input_config=manual)
    async with client().aio.live.connect(model=MODEL, config=config) as session:
        listener = Listener(session)
        task = asyncio.create_task(listener.run())
        if how == "streamed":
            await session.send_realtime_input(activity_start=types.ActivityStart())
            data = pcm(heard)
            for at in range(0, len(data), 3200):
                blob = types.Blob(data=data[at : at + 3200], mime_type="audio/pcm;rate=16000")
                await session.send_realtime_input(audio=blob)
                await asyncio.sleep(0.04)
            await session.send_realtime_input(activity_end=types.ActivityEnd())
        else:
            data = pcm(louder(heard) if how == "louder" else heard)
            blob = types.Blob(data=data, mime_type="audio/pcm;rate=16000")
            parts = [types.Part(inline_data=blob), types.Part(text=NOTE)]
            turn = types.Content(role="user", parts=parts)
            await session.send_client_content(turns=turn, turn_complete=True)
        await asyncio.sleep(5)
        task.cancel()
        return "".join(e[2] for e in listener.between("said", 0)).strip()


def verdict(said: str, word: str | None) -> str:
    text = said.lower()
    if not text:
        return "silent"
    if word and word in text:
        return "answered"
    asked = ("catch", "repeat", "again", "hear", "make out", "make that out", "quiet")
    return "asked to repeat" if any(a in text for a in asked) else "something else"


async def main() -> None:
    questions, chatter = recordings("utterances"), recordings("chatter")
    rng = np.random.default_rng(3)
    noises = {
        "click": np.concatenate([np.zeros(8000), rng.normal(0, 4000, 300), np.zeros(8000)]),
        "noise": rng.normal(0, 60, 24_000),
        "chatter 1": at_the_microphone(chatter[0], 0.02, 1),
        "chatter 2": at_the_microphone(chatter[1], 0.02, 2),
    }
    few = asyncio.Semaphore(5)
    rows: list[dict[str, Any]] = []

    async def run(how: str, kind: str, name: str, heard: Any, word: str | None) -> None:
        async with few:
            try:
                said = await trial(how, heard)
            except Exception as exc:
                rows.append({"how": how, "kind": kind, "name": name, "verdict": repr(exc)[:80]})
                return
        rows.append(
            {"how": how, "kind": kind, "name": name, "verdict": verdict(said, word), "said": said}
        )

    jobs = [
        run(how, f"question x{gain}", str(n), at_the_microphone(questions[n - 1], gain, n), word)
        for gain in (0.02, 0.012)
        for how in ("streamed", "again", "louder")
        for n, word in QUESTIONS.items()
    ]
    jobs += [run("louder", "no question", name, heard, None) for name, heard in noises.items()]
    await asyncio.gather(*jobs)
    counts: dict[str, dict[str, int]] = {}
    for row in rows:
        count = counts.setdefault(f"{row['kind']}, {row['how']}", {})
        count[row["verdict"]] = count.get(row["verdict"], 0) + 1
    for name in sorted(counts):
        print(name, counts[name])
    for row in rows:
        if row["how"] != "streamed" and row["verdict"] != "answered":
            print("  ", row["how"], row["kind"], row["name"], row.get("said", "")[:110])
    print("saved", save("k_not_caught", {"model": MODEL, "counts": counts, "trials": rows}, "live"))


if __name__ == "__main__":
    asyncio.run(main())
