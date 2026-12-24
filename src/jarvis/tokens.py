"""Roughly how many tokens a text costs, without asking the service.

Characters are a poor guide: Gemini spends a token on every digit and most symbols, so 8,000
characters are about 2,000 tokens of Python but 5,000 of a log. On nine files (code, docs, logs,
CSV, a lock file) this came to 0.93-1.20 times what Gemini's own counter said (ADR-0025).
"""

from __future__ import annotations

import re

_PARTS = re.compile(r"(?P<word>[A-Za-z]+)|(?P<other>[^\x00-\x7F]+)|[^ \t\r]")


def estimate_tokens(text: str) -> int:
    total = 0
    for part in _PARTS.finditer(text):
        length = part.end() - part.start()
        if part.lastgroup == "word":
            total += (length + 5) // 6
        elif part.lastgroup == "other":
            total += (length + 1) // 2  # other scripts: 4 characters a token in Hindi, 1 in some
        else:
            total += 1
    return total
