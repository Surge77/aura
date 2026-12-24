"""Durations as the Live API writes them."""

from __future__ import annotations

import re

_DURATION = re.compile(r"^\s*(\d+(?:\.\d+)?)s\s*$")  # protobuf Duration JSON, e.g. "9.5s"


def parse_duration(text: str | None) -> float:
    """Seconds in a protobuf Duration string; 0.0 when missing or malformed (act at once)."""
    match = _DURATION.match(text or "")
    return float(match.group(1)) if match else 0.0
