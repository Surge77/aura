"""The output of a program, short enough for a conversation."""

from __future__ import annotations

from jarvis.redact import redact

MAX_CHARS = 6_000  # about 2,000 tokens
_START_CHARS = 1_000


def shortened(output: str) -> str:
    """Redacted first, so that no secret can straddle the cut."""
    text = redact(output).text.strip()
    if len(text) <= MAX_CHARS:
        return text
    end = text[_START_CHARS - MAX_CHARS :]
    return f"{text[:_START_CHARS]}\n... (output left out)\n{end}"
