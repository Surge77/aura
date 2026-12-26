"""Hands things to Windows to open."""

from __future__ import annotations

import os
from pathlib import Path

from jarvis.pc import PcError


def open_url(url: str) -> None:
    """Open an http(s) address in the default browser. The caller has checked it (tools/web.py)."""
    if not url.startswith(("http://", "https://")):  # startfile runs programs just as happily
        raise ValueError("not a web address")
    os.startfile(url)  # noqa: S606 - the check above, and the user's key before it


def open_path(path: Path) -> None:
    """A folder or a file, in the program Windows has for it. The caller has checked what it is."""
    try:
        os.startfile(path)  # noqa: S606 - tools/files.py opens only documents and media
    except OSError as exc:
        raise PcError(f"Windows could not open it: {exc.strerror}.") from exc
