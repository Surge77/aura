"""Speaks bench/utterances.txt into bench/utterances/NN.wav with the Windows speech voices.

Synthetic speech, so the set is the same on every machine and anyone can rebuild it; the voices
rotate so the detector hears more than one speaker. A real voice is still the test that counts:
`aura talk --trace` measures that.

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
OUT = HERE / "utterances"
VOICES = ("Microsoft David Desktop", "Microsoft Zira Desktop")


def questions() -> list[str]:
    lines = (HERE / "utterances.txt").read_text(encoding="utf-8").splitlines()
    return [line.strip() for line in lines if line.strip() and not line.startswith("#")]


def main() -> None:
    powershell = shutil.which("powershell")
    if powershell is None:
        sys.exit("needs Windows PowerShell (System.Speech)")
    OUT.mkdir(exist_ok=True)
    manifest = [
        {"text": text, "voice": VOICES[i % len(VOICES)], "path": str(OUT / f"{i + 1:02}.wav")}
        for i, text in enumerate(questions())
    ]
    with tempfile.TemporaryDirectory() as scratch:
        path = Path(scratch) / "manifest.json"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        script = HERE / "speak.ps1"
        command = [powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)]
        subprocess.run([*command, "-Manifest", str(path)], check=True)  # noqa: S603
    print(f"wrote {len(manifest)} utterances to {OUT}")


if __name__ == "__main__":
    main()
