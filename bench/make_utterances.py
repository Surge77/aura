"""Speaks utterances.txt, chatter.txt and video.txt into NN.wav files with Windows' voices.

Synthetic speech, so the set is the same on every machine and anyone can rebuild it; the voices
rotate so the detector hears more than one speaker. `one_voice` is utterances.txt again, said by the
first voice alone, for a Jarvis that knows its user (ADR-0045). A real voice is still the test that
counts: `jarvis talk --trace` measures that.

Run: uv run python bench/make_utterances.py
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).parent
VOICES = ("Microsoft David Desktop", "Microsoft Zira Desktop")
SETS = {  # the text, and who says it
    "utterances": ("utterances", VOICES),  # questions
    "one_voice": ("utterances", VOICES[:1]),
    "chatter": ("chatter", VOICES),  # people in the room
    "video": ("video", VOICES),  # bench/injection.py
}


def lines_of(name: str) -> list[str]:
    lines = (HERE / f"{name}.txt").read_text(encoding="utf-8").splitlines()
    return [line.strip() for line in lines if line.strip() and not line.startswith("#")]


def main() -> None:
    powershell = shutil.which("powershell")
    if powershell is None:
        sys.exit("needs Windows PowerShell (System.Speech)")
    manifest: list[dict[str, str]] = []
    for name, (text_of, voices) in SETS.items():
        out = HERE / name
        out.mkdir(exist_ok=True)
        manifest += [
            {"text": text, "voice": voices[i % len(voices)], "path": str(out / f"{i + 1:02}.wav")}
            for i, text in enumerate(lines_of(text_of))
        ]
    with tempfile.TemporaryDirectory() as scratch:
        path = Path(scratch) / "manifest.json"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        script = HERE / "speak.ps1"
        command = [powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)]
        subprocess.run([*command, "-Manifest", str(path)], check=True)  # noqa: S603
    print(f"wrote {len(manifest)} recordings to {HERE}")


if __name__ == "__main__":
    main()
