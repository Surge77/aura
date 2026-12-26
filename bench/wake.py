"""Does "Jarvis" wake Jarvis, and does anything else? (M5.3, ADR-0037, ADR-0047)

Windows' voices say it, at three speeds, in the simulated rooms of room.py; then they say what only
sounds like it (wake.txt), and read this repository's documents aloud for over an hour. Everything
goes through the real standby, 10 ms at a time. The scores are kept, so one run answers for every
threshold. Synthetic voices are clearer than people: the user's own voice is still the test that
counts.

Needs `jarvis wake` and bench/make_utterances.py once, and PowerShell 7, which knows more of
Windows' voices.
Run: uv run python bench/wake.py --save      (about six minutes, most of it the hour)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import wave
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from jarvis.audio.model_files import WAKE, default_folder, missing
from jarvis.audio.standby import Standby
from jarvis.audio.vad import Silero
from jarvis.audio.wake import WakeWord
from room import HEADPHONES, LAPTOP, Acoustics, Floats, Samples, impulse, rumble

HERE = Path(__file__).parent
SPOKEN = HERE.parent / "runs" / "local" / "wake"
VOICES = ("David", "Zira", "Mark", "Ravi", "Heera", "Hemant", "Kalpana")  # US, Indian, Hindi
CALLS = ("Jarvis", "Jarvis, what time is it?", "Hey Jarvis", "Hey Jarvis, what time is it?")
SPEEDS = (-3, 0, 3)
ROOMS = ("headset", "laptop", "people")  # the last: a laptop, with others talking nearby
PEOPLE = 0.04  # their gain; the user's is 0.1
WORDS_EACH = 1500  # for every voice; together about an hour
WORDS_AT_ONCE = 60
THRESHOLDS = (0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)
APART = 25  # steps: two seconds between two false alarms, else it is the same one
WORKERS = 6
PAUSE_S = 2


@dataclass(frozen=True)
class Clip:
    kind: str  # "call", "near" or "speech"
    voice: str
    speed: int
    text: str
    room: str = "headset"

    @property
    def file(self) -> Path:
        name = hashlib.sha256(self.text.encode()).hexdigest()[:12]
        return SPOKEN / f"{self.voice}.{self.speed}.{name}.wav"


class Scores(WakeWord):
    """Never says yes, and remembers how close it was."""

    def __init__(self, folder: Path) -> None:
        self.seen: list[float] = []
        super().__init__(folder, threshold=2.0)

    def score(self, step: bytes) -> float:
        self.seen.append(super().score(step))
        return self.seen[-1]


def documents() -> list[str]:
    """Pieces of text without the name in them."""
    root, words = HERE.parent / "docs", list[str]()
    for path in sorted([*root.glob("journal/*.md"), *root.glob("adr/*.md")]):
        text = re.sub(
            r"```.*?```|`[^`]*`|\(\S*\)|https?:\S+", " ", path.read_text("utf-8"), flags=re.S
        )
        words += re.sub(r"[^A-Za-z0-9.,;:'?! -]", " ", re.sub(r"(?i)jarvis", "it", text)).split()
    size = WORDS_AT_ONCE
    return [" ".join(words[at : at + size]) for at in range(0, len(words) - size, size)]


def clips(voices: Sequence[str]) -> list[Clip]:
    near = [
        line.strip()
        for line in (HERE / "wake.txt").read_text("utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    ]
    each, texts = WORDS_EACH // WORDS_AT_ONCE, documents()
    return [
        *(Clip("call", v, s, t, r) for v in voices for s in SPEEDS for t in CALLS for r in ROOMS),
        *(Clip("near", v, 0, t) for v in voices for t in near),
        *(
            Clip("speech", v, 0, f"{text}.")
            for n, v in enumerate(voices)
            for text in texts[n * each : (n + 1) * each]
        ),
    ]


_SPEAK = """
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, 16, 1)
if ($args[0] -eq 'voices') { $s.GetInstalledVoices() | % { $_.VoiceInfo.Name }; exit }
foreach ($c in (Get-Content -Raw -Encoding utf8 $args[0] | ConvertFrom-Json)) {
    $s.SelectVoice('Microsoft ' + $c.voice); $s.Rate = $c.speed
    $s.SetOutputToWaveFile($c.path + '.part', $f); $s.Speak($c.text); $s.SetOutputToNull()
    Move-Item -Force -LiteralPath ($c.path + '.part') -Destination $c.path
}
"""


def _powershell(*args: str) -> str:
    found = shutil.which("pwsh")
    if found is None:
        sys.exit("needs PowerShell 7 (pwsh)")
    script = SPOKEN / "speak.ps1"
    SPOKEN.mkdir(parents=True, exist_ok=True)
    script.write_text(_SPEAK, encoding="utf-8")
    command = [found, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), *args]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout  # noqa: S603


def speak(wanted: Sequence[Clip]) -> None:
    def one(voice: str) -> None:
        todo = {c.file: c for c in wanted if c.voice == voice and not c.file.exists()}
        if todo:
            rows = [
                {"voice": c.voice, "speed": c.speed, "text": c.text, "path": str(path)}
                for path, c in todo.items()
            ]
            manifest = SPOKEN / f"{voice}.json"
            manifest.write_text(json.dumps(rows), encoding="utf-8")
            _powershell(str(manifest))

    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(one, {c.voice for c in wanted}))


def _read(path: Path) -> Samples:
    with wave.open(str(path)) as file:
        return np.frombuffer(file.readframes(file.getnframes()), dtype=np.int16)


def at_the_microphone(clip: Clip) -> Samples:
    """The clip, with PAUSE_S of the room before and after it."""
    acoustics: Acoustics = HEADPHONES if clip.room == "headset" else LAPTOP
    quiet = np.zeros(PAUSE_S * 16_000)
    dry: Floats = np.concatenate([quiet, _read(clip.file).astype(np.float64), quiet])
    # As room.py has it: next to the mouth, the voice arrives as it is.
    response = impulse(acoustics, 2) if acoustics.reverb else np.ones(1)
    heard = np.convolve(dry, response)[: len(dry)] * acoustics.user
    heard += np.random.default_rng(2).normal(0, acoustics.noise, len(dry))
    if acoustics.hum:
        heard += np.resize(rumble(acoustics.hum), len(dry))
    if clip.room == "people":
        talk = np.concatenate([_read(path) for path in sorted((HERE / "chatter").glob("*.wav"))])
        far = np.resize(talk.astype(np.float64), len(dry))
        heard += np.convolve(far, impulse(acoustics, 3, direct=0.5))[: len(dry)] * PEOPLE
    return np.clip(heard, -32768, 32767).astype(np.int16)


def listen(clip: Clip) -> dict[str, Any]:
    word = Scores(default_folder(os.environ))
    standby, sound = Standby(word, Silero()), at_the_microphone(clip)
    word.seen.clear()
    for at in range(0, len(sound) - 159, 160):
        standby.hear(sound[at : at + 160].tobytes())
    peaks, last = list[float](), -APART
    for step, score in enumerate(word.seen):
        if score < min(THRESHOLDS):
            continue
        if step - last >= APART:
            peaks.append(score)
        else:
            peaks[-1] = max(peaks[-1], score)
        last = step
    text = clip.text if clip.kind != "speech" or peaks else ""
    row = {**asdict(clip), "text": text, "seconds": round(len(sound) / 16_000, 1)}
    return {**row, "peaks": [round(peak, 3) for peak in peaks]}


def report(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    def woken(kind: str, limit: float, **only: str) -> str:
        those = [r for r in rows if r["kind"] == kind and all(r[k] == v for k, v in only.items())]
        return f"{sum(any(p >= limit for p in r['peaks']) for r in those)}/{len(those)}"

    speech = [r["seconds"] - 2 * PAUSE_S for r in rows if r["kind"] == "speech"]
    alarms = [peak for r in rows if r["kind"] == "speech" for peak in r["peaks"]]
    return {
        "hours_of_speech": round(sum(speech) / 3600, 2),
        "by_threshold": {
            str(limit): {
                **{
                    f'"{call}", {room}': woken("call", limit, room=room, text=call)
                    for call in CALLS
                    for room in ROOMS
                },
                "sounds like it": woken("near", limit),
                "false alarms in the speech": sum(peak >= limit for peak in alarms),
            }
            for limit in THRESHOLDS
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--save", action="store_true")
    parser.add_argument("--only", choices=["call", "near", "speech"])
    args = parser.parse_args()
    if missing(default_folder(os.environ), WAKE):
        sys.exit("run `jarvis wake` first")
    if not any((HERE / "chatter").glob("*.wav")):
        sys.exit("run bench/make_utterances.py first: it makes the people who talk nearby")
    there = _powershell("voices").split("\n")
    voices = [v for v in VOICES if any(line.strip() == f"Microsoft {v}" for line in there)]
    wanted = [c for c in clips(voices) if args.only in (None, c.kind)]
    speak(wanted)
    with ProcessPoolExecutor(WORKERS) as pool:
        rows = list(pool.map(listen, wanted, chunksize=8))
    result = {"voices": voices, **report(rows), "clips": rows}
    print(json.dumps({k: v for k, v in result.items() if k != "clips"}, indent=1))
    if args.save:
        stamp = datetime.now().astimezone().strftime("%Y%m%dT%H%M%S")
        file = HERE / "results" / f"wake.{stamp}.json"
        file.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8", newline="\n")
        print("saved", file.name)


if __name__ == "__main__":
    main()
