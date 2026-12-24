"""Remove key-shaped strings from text before it leaves the machine.

Reading a file means sending it to Google (THREAT_MODEL). The deny list keeps obvious secret files
out; this catches secrets that live inside ordinary files (a key pasted into a config, a token in
a log, credentials in a remote URL). It is pattern matching, so it narrows the leak, it does not
close it.

Every pattern here is linear-time on adversarial input: key names are length-bounded and the
keyword check happens in Python, not in a backtracking regex (a file must not be able to stall
the event loop).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

REDACTED = "[REDACTED]"

_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        # An unterminated block (file cut off, or a malformed key) is redacted to the end.
        "private key block",
        re.compile(
            r"-----BEGIN [A-Z ]{0,40}PRIVATE KEY-----"
            r"(?:.*?-----END [A-Z ]{0,40}PRIVATE KEY-----|.*\Z)",
            re.DOTALL,
        ),
    ),
    # No leading \b: a key glued to other text (minified config, a cut file) must still match.
    ("google api key", re.compile(r"AIza[0-9A-Za-z_\-]{35}(?![0-9A-Za-z_\-])")),
    ("github token", re.compile(r"\b(?:gh[pousr]_[0-9A-Za-z]{36,}|github_pat_[0-9A-Za-z_]{40,})")),
    ("aws access key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("openai/anthropic key", re.compile(r"\bsk-(?:ant-|proj-)?[0-9A-Za-z_\-]{20,}")),
    ("slack token", re.compile(r"\bxox[abpors]-[0-9A-Za-z-]{10,}")),
    # Not \b: after each "-" of a planted "eyJ-eyJ-..." it would search to the end again.
    (
        "jwt",
        re.compile(
            r"(?<![0-9A-Za-z_\-])eyJ[0-9A-Za-z_\-]{10,}\.[0-9A-Za-z_\-]{10,}\.[0-9A-Za-z_\-]{10,}"
        ),
    ),
)

# user:password@ inside a URL (git remotes, database URLs).
_URL_CREDENTIALS = re.compile(r"(?i)\b([a-z][a-z0-9+.\-]{0,20}://[^\s/:@]{1,256}:)[^\s/@]{1,512}@")

# A name followed by ':' or '=' at a line start or a JSON property boundary. The name is bounded
# to 64 characters, so a long unbroken run cannot cause quadratic backtracking. A line can also
# begin with the mark some Windows programs put at the start of a file, and end in "\r\n" or in
# anything else that Python counts as white space but `$` does not as the end of a line.
_ENDS = r"\r\f\v\x1c-\x1e\x85\u2028\u2029"
_ASSIGNMENT = re.compile(
    r"""(?m)(?P<pre>(?:^\ufeff?|[{,"""
    + _ENDS
    + r"""])[ \t]*(?:export[ \t]+)?(?P<kq>["']?)(?P<key>[\w.\-]{1,64})(?P=kq)"""
    r"""[ \t]*[:=][ \t]*)"""
    r"""(?:(?P<q>["'])(?P<qv>[^"'\n]{8,4096})(?P=q)"""
    r"""|(?P<uv>[^\s"'()\[\]{},;]{8,4096})(?=[ \t]*(?:[,}""" + _ENDS + r"""]|\#|$)))"""
)
_SECRET_NAME = re.compile(r"secret|token|password|passwd|api[_\-]?key|private[_\-]?key", re.I)


@dataclass(frozen=True)
class Redaction:
    text: str
    found: tuple[str, ...]  # pattern names, for the audit log; never the secret itself


def _blank(match: re.Match[str]) -> str:
    return REDACTED + "\n" * match.group().count("\n")  # line numbers after it stay right


def redact(text: str) -> Redaction:
    found: list[str] = []
    for name, pattern in _PATTERNS:
        text, n = pattern.subn(_blank, text)
        found.extend([name] * n)

    text, n = _URL_CREDENTIALS.subn(lambda m: f"{m.group(1)}{REDACTED}@", text)
    found.extend(["url credentials"] * n)

    def assignment(match: re.Match[str]) -> str:
        if not _SECRET_NAME.search(match.group("key")):
            return match.group(0)
        found.append("secret-named assignment")
        quote = match.group("q") or ""
        return f"{match.group('pre')}{quote}{REDACTED}{quote}"

    text = _ASSIGNMENT.sub(assignment, text)
    return Redaction(text=text, found=tuple(found))
