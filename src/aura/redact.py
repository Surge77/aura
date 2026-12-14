"""Remove key-shaped strings from text before it leaves the machine.

Reading a file means sending it to Google (THREAT_MODEL). The deny list keeps obvious secret files
out; this catches secrets that live inside ordinary files (a key pasted into a config, a token in
a log). It is pattern matching, so it narrows the leak, it does not close it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

REDACTED = "[REDACTED]"

_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "private key block",
        re.compile(
            r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.DOTALL
        ),
    ),
    ("google api key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("github token", re.compile(r"\b(?:gh[pousr]_[0-9A-Za-z]{36,}|github_pat_[0-9A-Za-z_]{40,})")),
    ("aws access key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("openai/anthropic key", re.compile(r"\bsk-(?:ant-|proj-)?[0-9A-Za-z_\-]{20,}")),
    ("slack token", re.compile(r"\bxox[abpors]-[0-9A-Za-z-]{10,}")),
    ("jwt", re.compile(r"\beyJ[0-9A-Za-z_\-]{10,}\.[0-9A-Za-z_\-]{10,}\.[0-9A-Za-z_\-]{10,}")),
    (
        "assignment of a secret-named variable",
        re.compile(
            r"(?im)^(\s*(?:export\s+)?[\"']?[\w.-]*"
            r"(?:secret|token|password|passwd|api[_-]?key|private[_-]?key)"
            r"[\w.-]*[\"']?\s*[:=]\s*)([\"']?)[^\s\"'()\[\]{},]{8,}\2(?=\s*,?\s*(?:#.*)?$)"
        ),
    ),
)


@dataclass(frozen=True)
class Redaction:
    text: str
    found: tuple[str, ...]  # pattern names, for the audit log; never the secret itself


def redact(text: str) -> Redaction:
    found: list[str] = []
    for name, pattern in _PATTERNS:
        if name == "assignment of a secret-named variable":
            text, n = pattern.subn(lambda m: f"{m.group(1)}{REDACTED}", text)
        else:
            text, n = pattern.subn(REDACTED, text)
        found.extend([name] * n)
    return Redaction(text=text, found=tuple(found))
