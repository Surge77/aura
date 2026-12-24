"""Shared helpers for the M0 spikes. Throwaway code: not part of the jarvis package.

The spikes answer questions the design depends on (see docs/PLAN.md, M0). They print what they
measure and write a JSON result into spikes/results/ so the numbers in the journal are traceable.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from google import genai
from google.genai import types

MODEL = os.environ.get("JARVIS_SPIKE_MODEL", "gemini-4-live")
IN_RATE = 16_000
OUT_RATE = 24_000
RESULTS = Path(__file__).parent / "results"


def client() -> genai.Client:
    if not os.environ.get("GEMINI_API_KEY"):
        raise SystemExit("GEMINI_API_KEY is not set")
    return genai.Client(http_options={"api_version": "v1beta"})


def base_config(**extra: Any) -> types.LiveConnectConfig:
    return types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        **extra,
    )


@dataclass
class Turn:
    """Everything observed during one model turn, with times relative to `t0`."""

    t0: float
    first_audio_ms: float | None = None
    done_ms: float | None = None
    audio: bytearray = field(default_factory=bytearray)
    said: str = ""
    heard: str = ""
    events: list[str] = field(default_factory=list)
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    usage: dict[str, Any] = field(default_factory=dict)

    def ms(self) -> float:
        return round((time.perf_counter() - self.t0) * 1000, 1)

    def summary(self) -> dict[str, Any]:
        d = asdict(self)
        d.pop("audio")
        d.pop("t0")
        d["audio_seconds"] = round(len(self.audio) / 2 / OUT_RATE, 2)
        return d


def observe(turn: Turn, msg: types.LiveServerMessage) -> None:
    """Record one server message into `turn`."""
    sc = msg.server_content
    if sc is not None:
        if sc.model_turn and sc.model_turn.parts:
            for part in sc.model_turn.parts:
                if part.inline_data and part.inline_data.data:
                    if turn.first_audio_ms is None:
                        turn.first_audio_ms = turn.ms()
                    turn.audio.extend(part.inline_data.data)
        if sc.output_transcription and sc.output_transcription.text:
            turn.said += sc.output_transcription.text
        if sc.input_transcription and sc.input_transcription.text:
            turn.heard += sc.input_transcription.text
        if sc.interrupted:
            turn.events.append(f"interrupted@{turn.ms()}")
        if sc.turn_complete:
            turn.done_ms = turn.ms()
            turn.events.append(f"turn_complete@{turn.done_ms}")
    if msg.tool_call and msg.tool_call.function_calls:
        for fc in msg.tool_call.function_calls:
            turn.tool_calls.append({"id": fc.id, "name": fc.name, "args": fc.args, "at": turn.ms()})
    if msg.tool_call_cancellation:
        turn.events.append(f"tool_call_cancellation{msg.tool_call_cancellation.ids}@{turn.ms()}")
    if msg.go_away:
        turn.events.append(f"go_away({msg.go_away.time_left})@{turn.ms()}")
    if msg.session_resumption_update and msg.session_resumption_update.resumable:
        turn.events.append(f"resumable_handle@{turn.ms()}")
    if msg.usage_metadata:
        turn.usage = msg.usage_metadata.model_dump(exclude_none=True, mode="json")


def to_16k(pcm24: bytes) -> bytes:
    """Resample 24 kHz int16 mono to 16 kHz by linear interpolation (good enough for a spike)."""
    src = np.frombuffer(pcm24, dtype=np.int16).astype(np.float32)
    n_out = int(len(src) * IN_RATE / OUT_RATE)
    x_new = np.linspace(0, len(src) - 1, n_out)
    out = np.interp(x_new, np.arange(len(src)), src)
    return out.astype(np.int16).tobytes()


def chunks(pcm: bytes, ms: int = 20, rate: int = IN_RATE) -> list[bytes]:
    step = rate * 2 * ms // 1000
    return [pcm[i : i + step] for i in range(0, len(pcm), step)]


def save(name: str, result: dict[str, Any], mode: str = "default") -> Path:
    """Write one run's result under a unique name, so no run ever overwrites another."""
    RESULTS.mkdir(exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%S")
    path = RESULTS / f"{name}.{mode}.{stamp}.json"
    path.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    return path
