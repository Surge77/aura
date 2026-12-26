"""Does Jarvis know the user's voice? Recordings of many people, through everything it hears with.

FOLDER has one folder of recordings (.wav, or .raw: 16 kHz, 16 bit) for each person. Each of them is
the user once: 20 seconds teach Jarvis their voice. Then they, and other people of the same
collection, talk to it in the simulated laptop room: a turn is let through or not by the same code
as in `jarvis talk`, with its canceller, noise suppression and speech detector.

Collections: people whose folder names begin with the same three letters are compared with each
other only, so that it is the voice and not the microphone that differs.

Run: uv run python bench/voices.py FOLDER [--part 1/4]   (parts can run at the same time)
     uv run python bench/voices.py --sum      (adds the parts up and writes the result)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
import wave
from collections.abc import Sequence
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
sys.path[:0] = [str(HERE.parent / "tests")]

import numpy as np

from jarvis.audio.ears import Ears
from jarvis.audio.echo import MIC_FRAME_BYTES, EchoMode, make_cleaner
from jarvis.audio.model_files import default_folder
from jarvis.audio.playback import Playback
from jarvis.audio.vad import Silero
from jarvis.audio.voiceprint import SECOND_FILE, VOICE_FILE, VoiceModel, alike, average
from jarvis.audio.whose import Whose
from jarvis.session.ports import Onset
from room import LAPTOP, Samples, impulse, rumble

RESULTS = HERE / "results"
RATE = 16_000
TAUGHT_S = 20
LENGTHS = (0.5, 1.0, 1.5, 2.0, 3.0)  # seconds, from the first sound
LONG_S = 15.0  # somebody who goes on and on, like a television
OTHERS = 6  # people for each user
LEVEL = 3500  # peak of the user at the microphone
HUM = rumble(1.0)


class Turns:
    """The session, as far as the ears see it."""

    def __init__(self) -> None:
        self.understood = 0
        self.taken = False

    def voice_onset(self, *, sure: bool = True) -> Onset:
        self.taken = self.taken or sure
        return Onset.TURN if sure else Onset.UNSURE

    def confirm_barge_in(self) -> None: ...
    def dismiss_barge_in(self) -> None: ...
    def finish_barge_in(self, pcm: bytes) -> None: ...
    async def send_audio(self, pcm: bytes) -> None: ...
    async def end_turn(self) -> None: ...


def read(path: Path) -> Samples:
    if path.suffix == ".raw":
        samples = np.fromfile(path, np.int16)
    else:
        with wave.open(str(path)) as file:
            samples = np.frombuffer(file.readframes(file.getnframes()), np.int16)
    blocks = samples[: len(samples) // 160 * 160].reshape(-1, 160).astype(np.float32)
    level = np.sqrt((blocks**2).mean(1))
    first = int(np.flatnonzero(level > 0.1 * np.percentile(level, 95))[0])
    return samples[max(0, first - 5) * 160 :]


def in_room(speech: Samples, seed: int) -> bytes:
    """At the laptop's microphone, with half a second of the room before and one after."""
    rng = np.random.default_rng(seed)
    heard = np.convolve(speech.astype(np.float64), impulse(LAPTOP, seed))
    heard *= LEVEL / max(1.0, float(np.percentile(np.abs(heard), 99)))
    heard = np.concatenate([np.zeros(RATE // 2), heard, np.zeros(RATE)])
    start = int(rng.integers(0, len(HUM) - len(heard)))
    heard += HUM[start : start + len(heard)] * LAPTOP.hum + rng.normal(0, LAPTOP.noise, len(heard))
    return np.clip(heard, -32768, 32767).astype(np.int16).tobytes()


def cleaned(pcm: bytes) -> bytes:
    cleaner = make_cleaner(EchoMode.CANCEL, Playback())
    frames = (pcm[i : i + MIC_FRAME_BYTES] for i in range(0, len(pcm), MIC_FRAME_BYTES))
    return b"".join(cleaner.clean(f) or b"" for f in frames if len(f) == MIC_FRAME_BYTES)


def taught(clips: Sequence[Samples]) -> Whose:
    """Knows whoever says these."""
    model = VoiceModel(default_folder(os.environ))
    voice = average([model.voice(cleaned(in_room(clip, i))) for i, clip in enumerate(clips)])
    return Whose(lambda pcm: alike(voice, model.voice(pcm)))


async def let_in(user: Any, model: VoiceModel, pcm: bytes) -> float | None:
    """Seconds until the turn was the user's; None if it never was."""
    whose = Whose(lambda said: alike(user, model.voice(said)))
    turns = Turns()
    ears = Ears(turns, make_cleaner(EchoMode.CANCEL, Playback()), Silero(), whose=whose)
    for i in range(0, len(pcm) - MIC_FRAME_BYTES + 1, MIC_FRAME_BYTES):
        await ears.hear(pcm[i : i + MIC_FRAME_BYTES])
        if turns.taken:
            return i / 2 / RATE - 0.5
    return None


def everybody(folder: Path) -> dict[str, list[Samples]]:
    clips: dict[str, list[Samples]] = {}
    for person in sorted(path for path in folder.iterdir() if path.is_dir()):
        files = [path for path in sorted(person.iterdir()) if path.suffix in (".wav", ".raw")]
        clips[person.name] = [clip for path in files if len(clip := read(path)) > RATE]
    return clips


async def run(kept: dict[str, list[Samples]], part: int, parts: int) -> list[dict[str, Any]]:
    model = VoiceModel(default_folder(os.environ))
    taught: dict[str, Any] = {}
    people = list(kept)
    for number, (name, clips) in enumerate(kept.items()):
        voices: list[Any] = []
        seconds = 0.0
        while clips and seconds < TAUGHT_S and len(clips) > 3:
            clip = clips.pop(0)[: 8 * RATE]
            seconds += len(clip) / RATE
            if number % parts == part:
                voices.append(model.voice(cleaned(in_room(clip, len(voices)))))
        if voices:
            taught[name] = average(voices)
    rows: list[dict[str, Any]] = []
    rng = np.random.default_rng(part)
    for name, user in taught.items():
        for k, clip in enumerate(kept[name][:3]):
            for seconds in LENGTHS:
                if len(clip) >= seconds * RATE:
                    pcm = in_room(clip[: int(seconds * RATE)], k)
                    rows.append({"user": True, "s": seconds, "in": await let_in(user, model, pcm)})
        others = [o for o in people if o != name and o[:3] == name[:3] and kept[o]]
        for other in rng.permutation(others)[:OTHERS]:
            clips = kept[str(other)]
            clip = clips[int(rng.integers(len(clips)))]
            seconds = float(rng.choice([s for s in LENGTHS if len(clip) >= s * RATE]))
            pcm = in_room(clip[: int(seconds * RATE)], 1)
            rows.append({"user": False, "s": seconds, "in": await let_in(user, model, pcm)})
        endless = np.concatenate(kept[str(rng.choice(others))])[: int(LONG_S * RATE)]
        if len(endless) == LONG_S * RATE:
            took = await let_in(user, model, in_room(endless, 2))
            rows.append({"user": False, "s": LONG_S, "in": took})
    return rows


def summed(rows: list[dict[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for who, of_user in (("the_user", True), ("others", False)):
        for seconds in (*LENGTHS, LONG_S):
            found = [row["in"] for row in rows if row["user"] is of_user and row["s"] == seconds]
            if found:
                passed = [took for took in found if took is not None]
                result.setdefault(who, {})[f"{seconds:g} s"] = {
                    "turns": len(found),
                    "let_through": len(passed),
                    "percent": round(100 * len(passed) / len(found), 1),
                    "known_after_s": round(float(np.median(passed)), 2) if passed else None,
                }
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path, nargs="?")
    parser.add_argument("--part", default="1/1")
    parser.add_argument("--parts-in", type=Path, default=HERE / "results" / "voices.parts")
    parser.add_argument("--sum", action="store_true")
    args = parser.parse_args()
    if args.sum:
        files = sorted(args.parts_in.glob("*.json"))
        rows = [row for file in files for row in json.loads(file.read_text())]
        result = {
            "models": [VOICE_FILE, SECOND_FILE],
            "room": "laptop",
            "taught_s": TAUGHT_S,
        } | summed(rows)
        path = RESULTS / f"voices.laptop.{time.strftime('%Y%m%dT%H%M%S')}.json"
        path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(json.dumps(result, indent=2), f"\nsaved {path}")
        return
    part, parts = (int(n) for n in args.part.split("/"))
    began = time.perf_counter()
    rows = asyncio.run(run(everybody(args.folder), part - 1, parts))
    args.parts_in.mkdir(parents=True, exist_ok=True)
    (args.parts_in / f"{part}.json").write_text(json.dumps(rows))
    print(f"part {part}: {len(rows)} turns in {time.perf_counter() - began:.0f} s")


if __name__ == "__main__":
    main()
