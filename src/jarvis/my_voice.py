"""The user's voice as Jarvis remembers it: 448 numbers in a file, not a recording (ADR-0045).

If the file is there, Jarvis listens to nobody else. `jarvis voice learn` makes it.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import cast

import numpy as np

from jarvis.audio.model_files import VOICE, missing
from jarvis.audio.voiceprint import SIZE, Floats, VoiceModel, alike
from jarvis.audio.whose import Whose
from jarvis.files import write_whole

AGAIN = '"jarvis voice learn" makes a new one, "jarvis voice forget" does without.'


class VoiceError(Exception):
    """Jarvis cannot use the voice it knows. The message is fit to show the user."""


def default_path(environ: Mapping[str, str] = os.environ) -> Path:
    base = environ.get("APPDATA")
    return (Path(base) if base else Path.home() / ".config") / "jarvis" / "voice.json"


def save(path: Path, voice: Floats) -> None:
    numbers = [round(float(number), 6) for number in voice]
    try:
        write_whole(path, json.dumps({"model": _model(), "voice": numbers}) + "\n")
    except OSError as exc:
        raise VoiceError(f"Cannot write {path}: {exc.strerror}.") from exc


def load(path: Path) -> Floats | None:
    """None if there is none. One that cannot be read is an error: Jarvis must not obey everybody
    because a file is broken."""
    try:
        found: object = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise VoiceError(f"Cannot read your voice in {path}. {AGAIN}") from exc
    known = cast("dict[str, object]", found) if isinstance(found, dict) else {}
    try:
        voice = np.array(known.get("voice"), dtype=np.float32)
    except (TypeError, ValueError):
        voice = np.zeros(0, dtype=np.float32)
    whole = voice.shape == (SIZE,) and 0.9 < alike(voice, voice) < 1.1
    if known.get("model") != _model() or not whole:
        raise VoiceError(f"The voice in {path} is not one this Jarvis can use. {AGAIN}")
    return voice


def forget(path: Path) -> bool:
    """Whether there was one."""
    try:
        path.unlink()
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise VoiceError(f"Cannot delete {path}: {exc.strerror}.") from exc
    return True


def only_user(path: Path, models: Path) -> Whose | None:
    """What tells the user from others; None if Jarvis does not know their voice."""
    voice = load(path)
    if voice is None:
        return None
    if missing(models, VOICE):
        raise VoiceError(f"The model that knows your voice is missing. {AGAIN}")
    model = VoiceModel(models)
    return Whose(lambda pcm: alike(voice, model.voice(pcm)))


def _model() -> str:
    """Voices of different models cannot be compared."""
    return "+".join(file.sha256[:12] for file in VOICE.files)
