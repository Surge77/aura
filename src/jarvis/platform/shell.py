"""Hands things to Windows to open."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from jarvis.pc import PcError
from jarvis.platform.admin import is_admin


def start(what: str) -> None:
    """With the rights the user has, also if Jarvis has more: Explorer starts it then (ADR-0051).
    The callers decide what may be started."""
    if is_admin():
        windows = Path(os.environ.get("SYSTEMROOT", r"C:\Windows"))
        subprocess.Popen([str(windows / "explorer.exe"), what])  # noqa: S603 - no shell
    else:
        os.startfile(what)  # noqa: S606


def open_url(url: str) -> None:
    """Open an http(s) address in the default browser. The caller has checked it (tools/web.py)."""
    if not url.startswith(("http://", "https://")):  # startfile runs programs just as happily
        raise ValueError("not a web address")
    start(url)


def open_path(path: Path) -> None:
    """A folder or a file, in the program Windows has for it. The caller has checked what it is."""
    try:
        start(str(path))
    except OSError as exc:
        raise PcError(f"Windows could not open it: {exc.strerror}.") from exc
