"""What Jarvis does not do, whoever asks, even without limits (ADR-0049).

It never asks about these: it refuses. A pattern finds the plain way to write a command and not
every other one, so this is against a mistake or a misheard word, not against an attacker.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from pathlib import Path, PureWindowsPath

_START = r"(?:^|[;|&({\n])\s*"  # where a command begins
_NOT_FILES = r"(?![^;|\n]*\b(?:env|hkcu|hklm|alias|variable|function):)"
_DELETE = re.compile(
    rf"{_START}(?:remove-item|ri|rm|del|erase|rmdir|rd)(?=\s|$){_NOT_FILES}", re.IGNORECASE
)
_DISK = re.compile(
    _START + r"(?:format-volume|clear-disk|initialize-disk|remove-partition|diskpart|bcdedit|"
    r"format(?:\.com)?\s+[a-z]:|cipher\s+/w|vssadmin\s+delete|wbadmin\s+delete|reagentc\s+/disable)",
    re.IGNORECASE,
)
_ITS_OWN = re.compile(
    r"jarvis[\\/]+(?:voice\.json|settings\.toml|audit\.jsonl|projects\.txt)", re.IGNORECASE
)
_OF_THE_USER = ("USERPROFILE", "PUBLIC", "APPDATA", "LOCALAPPDATA")
_WHOLE = (*_OF_THE_USER, "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA")


def refusal(command: str) -> str | None:
    """Why this command is not run; None if it is."""
    if _DISK.search(command):
        return "Jarvis never wipes a disk or changes how Windows starts. Tell the user so."
    if _ITS_OWN.search(command):
        return "That is one of Jarvis's own files, and no command may touch it. Tell the user so."
    if _DELETE.search(command):
        return "Not done. Delete with delete_files instead: it uses the Recycle Bin."
    return None


def too_much(path: Path, environ: Mapping[str, str] = os.environ) -> bool:
    """Whether deleting this would take Windows, all programs or all of the user's files."""
    asked = PureWindowsPath(str(path).casefold())
    whole = [environ.get(name) for name in _WHOLE]
    folders = [PureWindowsPath(folder.casefold()) for folder in whole if folder]
    windows = PureWindowsPath(environ.get("SYSTEMROOT", r"C:\Windows").casefold())
    if asked == PureWindowsPath(asked.anchor) or asked.is_relative_to(windows):
        return True
    return any(folder.is_relative_to(asked) for folder in (*folders, windows))
