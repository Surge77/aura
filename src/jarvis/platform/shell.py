"""Hands things to Windows to open."""

from __future__ import annotations

import os


def open_url(url: str) -> None:
    """Open an http(s) address in the default browser. The caller has checked it (tools/web.py)."""
    if not url.startswith(("http://", "https://")):  # startfile runs programs just as happily
        raise ValueError("not a web address")
    os.startfile(url)  # noqa: S606 - the check above, and the user's key before it
