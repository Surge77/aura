"""Latency numbers from a trace (`jarvis.trace`): per turn, per barge-in, and their percentiles.

A turn starts at `end_turn`, when Jarvis told the server the user had finished. A bench also
marks `speech_end`, the true end of the recorded speech, which a live run cannot know; there the
detector's end silence stands in for it. A barge-in starts at a `voice_onset` (or a `barge_in` the
bench marks) while Jarvis is speaking, and ends when it stops: the state leaves `speaking`.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

from jarvis.audio.vad import VadSettings
from jarvis.trace import Record

END_SILENCE_MS = VadSettings().end_silence_s * 1000


@dataclass
class Turn:
    end_turn_ms: float
    speech_end_ms: float | None = None  # only a bench knows it
    first_audio_ms: float | None = None  # received from the server
    first_sound_ms: float | None = None  # handed to the speaker
    tools: list[str] = field(default_factory=list[str])
    whole: bool = False  # said over Jarvis: the old answer goes on until `interrupted` (ADR-0023)

    def _since_speech(self, at: float | None) -> float | None:
        if at is None:
            return None
        start = self.speech_end_ms
        if start is None:
            start = self.end_turn_ms - END_SILENCE_MS
        return round(at - start, 1)

    @property
    def to_first_audio_ms(self) -> float | None:
        """End of speech to the first audio received."""
        return self._since_speech(self.first_audio_ms)

    @property
    def to_first_sound_ms(self) -> float | None:
        """End of speech to the first sound played: what the user waits through, less the
        device's output latency."""
        return self._since_speech(self.first_sound_ms)


@dataclass
class BargeIn:
    onset_ms: float
    silent_ms: float | None = None

    @property
    def to_silent_ms(self) -> float | None:
        return None if self.silent_ms is None else round(self.silent_ms - self.onset_ms, 1)


def turns(records: Sequence[Record]) -> list[Turn]:
    found: list[Turn] = []
    speech_end: float | None = None
    current: Turn | None = None
    complete = said_over = False
    for record in records:
        ms, event = record["ms"], record["event"]
        if event == "speech_end":
            speech_end = ms
        elif event == "barge_in_confirmed":
            said_over = True  # what is sent whole next is new
        elif event == "end_turn" and not said_over and _sent_again(record, current, speech_end):
            continue  # the user has waited since the first time
        elif event == "end_turn":
            said_over = False
            current, complete = Turn(ms, speech_end, whole=record.get("whole", False)), False
            speech_end = None
            found.append(current)
        elif current is None:
            continue
        elif event == "first_audio" and current.first_audio_ms is None:
            current.first_audio_ms = ms
        elif event == "first_sound" and current.first_sound_ms is None:
            current.first_sound_ms = ms
        elif event == "tool_call" and not complete:
            current.tools.append(record["name"])
        elif event == "turn_complete" and current.first_audio_ms is not None:
            complete = True  # generated, but a short answer may not have reached the speaker yet
        elif event == "interrupted" and current.whole:
            current.first_audio_ms = current.first_sound_ms = None  # that was the old answer's
            current.whole = False
        elif event == "interrupted" and current.first_audio_ms is not None:
            current = None  # later audio belongs to no turn of ours
    return found


def _sent_again(record: Record, current: Turn | None, speech_end: float | None) -> bool:
    """The same words once more, whole, because the server showed no sign of them (ADR-0026)?"""
    return (
        record.get("whole", False)
        and speech_end is None
        and current is not None
        and not current.tools
        and current.first_audio_ms is None
    )


def barge_ins(records: Sequence[Record]) -> list[BargeIn]:
    found: list[BargeIn] = []
    speaking = False
    current: BargeIn | None = None
    marked = False  # by a bench, which knows the user is talking
    for record in records:
        ms, event = record["ms"], record["event"]
        if event == "state":
            now_speaking = record["state"] == "speaking"
            if current is not None and speaking and not now_speaking:
                current.silent_ms = ms
                current = None
            speaking = now_speaking
        elif event in ("voice_onset", "barge_in") and speaking and current is None:
            current, marked = BargeIn(ms), event == "barge_in"
            found.append(current)
        elif event == "barge_in_dismissed" and current is not None and not marked:
            found.remove(current)  # not the user, by the detector's own verdict
            current = None
    return found


def percentile(values: Sequence[float], p: float) -> float:
    """Nearest rank: always a value that was measured."""
    if not values:
        raise ValueError("no values")
    ordered = sorted(values)
    return ordered[max(0, math.ceil(p / 100 * len(ordered)) - 1)]


def stats(values: Sequence[float | None]) -> dict[str, float | int] | None:
    measured = [v for v in values if v is not None]
    if not measured:
        return None
    return {
        "n": len(measured),
        "p50": percentile(measured, 50),
        "p95": percentile(measured, 95),
        "min": min(measured),
        "max": max(measured),
    }


def summary(records: Sequence[Record]) -> dict[str, object]:
    found = turns(records)
    with_tools = [t for t in found if t.tools]
    plain = [t for t in found if not t.tools]
    return {
        "turns": len(found),
        "unanswered": sum(t.first_audio_ms is None for t in found),
        "speech_end_measured": all(t.speech_end_ms is not None for t in found),
        "to_first_audio_ms": stats([t.to_first_audio_ms for t in found]),
        "to_first_sound_ms": stats([t.to_first_sound_ms for t in found]),
        "to_first_sound_no_tool_ms": stats([t.to_first_sound_ms for t in plain]),
        "to_first_sound_with_tool_ms": stats([t.to_first_sound_ms for t in with_tools]),
        "barge_in_to_silent_ms": stats([b.to_silent_ms for b in barge_ins(records)]),
        # Onsets over Jarvis the detector dropped as its own echo or a cough (ADR-0022).
        "barge_ins_dismissed": sum(r["event"] == "barge_in_dismissed" for r in records),
    }


def describe(result: dict[str, object]) -> str:
    """A few lines a person can read."""
    lines = [
        f"turns {result['turns']} (unanswered {result['unanswered']}), "
        f"onsets over Jarvis dismissed {result['barge_ins_dismissed']}"
    ]
    if not result["speech_end_measured"]:
        lines.append(f"end of speech estimated as end_turn - {END_SILENCE_MS:.0f} ms")
    for key, value in result.items():
        if isinstance(value, dict):
            lines.append(
                f"{key:<30} n={value['n']:<3} p50={value['p50']:>7.0f}  p95={value['p95']:>7.0f}"
            )
    return "\n".join(lines)
