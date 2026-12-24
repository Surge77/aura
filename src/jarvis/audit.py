"""What Jarvis did and asked to do: append-only JSON lines, chained by hash (ADR-0027).

Each line holds the hash of the line before it and its own, so an edited, removed or inserted line
breaks the chain and `jarvis audit verify` says where. There is no secret in it: somebody who can
write the file can also write a whole new chain, or cut lines off its end.

Two copies of Jarvis can write to the same file: the end of the chain is read under a lock at every
append.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import msvcrt
import os
import re
import time
from collections.abc import Generator, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from io import FileIO
from pathlib import Path
from typing import Any

START = "0" * 64  # what the first line names as the one before it
_LINE = re.compile(rb'(\{.*"prev": "([0-9a-f]{64})"), "hash": "([0-9a-f]{64})"\}')
_LOCK_AT = 1 << 30  # Windows locks byte ranges and keeps readers out of them: one past any log
_LOCK_TRIES, _LOCK_WAIT_S = 50, 0.002
_TAIL_BYTES = 64 * 1024


class AuditError(Exception):
    """The log cannot be written or read. The message is fit to show the user."""


def default_path(environ: Mapping[str, str] = os.environ) -> Path:
    base = environ.get("LOCALAPPDATA")
    return (Path(base) if base else Path.home() / ".local" / "state") / "jarvis" / "audit.jsonl"


class AuditLog:
    def __init__(self, path: Path) -> None:
        self.path = path

    def append(self, event: str, *, durable: bool = False, **fields: Any) -> None:
        """Add one line. `durable`: do not return before it is on the disk."""
        now = datetime.now().astimezone().isoformat(timespec="milliseconds")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with FileIO(self.path, "a+") as file, _alone(file.fileno()):
                last = _last_line(file)
                body = json.dumps({"time": now, "event": event, **fields, "prev": _link(last)})
                digest = _sha(body[:-1].encode())
                line = f'{body[:-1]}, "hash": "{digest}"}}\n'
                # A line cut off by a crash stays as it is; `verify` reports it.
                file.write(("\n" if last and not last.endswith(b"\n") else "").encode())
                file.write(line.encode())
                if durable:
                    os.fsync(file.fileno())
        except OSError as exc:
            raise AuditError(f"Cannot write the log {self.path}: {exc.strerror or exc}.") from exc


@dataclass
class Report:
    lines: int = 0
    problems: list[str] = field(default_factory=list[str])


def verify(path: Path) -> Report:
    """Is every line as it was written, and none missing in between?"""
    report, expected = Report(), START
    for number, line in enumerate(_lines(path), 1):
        report.lines = number
        match = _LINE.fullmatch(line.rstrip(b"\r\n"))
        if match is None:
            report.problems.append(f"line {number} is damaged")
        else:
            if match[2].decode() != expected:
                report.problems.append(f"lines are missing or were added before line {number}")
            if _sha(match[1]) != match[3].decode():
                report.problems.append(f"line {number} was changed")
        expected = _link(line)
    return report


def entries(path: Path) -> Iterator[dict[str, Any]]:
    """What the log says, skipping damaged lines."""
    for line in _lines(path):
        with contextlib.suppress(ValueError):  # JSONDecodeError and UnicodeDecodeError are ones
            yield json.loads(line)


def _lines(path: Path) -> list[bytes]:
    try:
        return path.read_bytes().splitlines(keepends=True)
    except FileNotFoundError:
        return []
    except OSError as exc:
        raise AuditError(f"Cannot read the log {path}: {exc.strerror}.") from exc


def _link(line: bytes) -> str:
    """What the line after `line` names as the one before it."""
    if not line:
        return START
    match = _LINE.fullmatch(line.rstrip(b"\r\n"))
    return match[3].decode() if match else _sha(line.rstrip(b"\r\n"))


def _last_line(file: FileIO) -> bytes:
    size = file.seek(0, os.SEEK_END)
    file.seek(max(0, size - _TAIL_BYTES))
    lines = file.readall().splitlines(keepends=True)
    return lines[-1] if lines else b""


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@contextlib.contextmanager
def _alone(fd: int) -> Generator[None]:
    """No other Jarvis appends meanwhile."""
    for attempt in range(1, _LOCK_TRIES + 1):
        os.lseek(fd, _LOCK_AT, os.SEEK_SET)
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            break
        except OSError:
            if attempt == _LOCK_TRIES:
                raise
            time.sleep(_LOCK_WAIT_S)  # another one holds it for the time of one line
    try:
        yield
    finally:
        os.lseek(fd, _LOCK_AT, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
