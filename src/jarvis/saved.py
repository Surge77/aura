"""The options `jarvis talk` starts with, so that the user types them once (ADR-0039).

A small TOML file they can edit. `jarvis talk --save` writes it; no tool does, because it can say
that nothing needs the user's key.
"""

from __future__ import annotations

import json
import os
import tomllib
from collections.abc import Mapping
from pathlib import Path

from jarvis.files import write_whole

Value = str | bool

TEXTS = (
    "root",
    "key",
    "approve_key",
    "deny_key",
    "look_key",
    "microphone",
    "speaker",
    "echo",
)
SWITCHES = ("wake", "full_access", "unlimited", "display", "recordable")
_HEAD = "# What `jarvis talk` starts with. An option on the command line wins over what is here.\n"


class SavedError(Exception):
    """The file cannot be used. The message is fit to show the user."""


def default_path(environ: Mapping[str, str] = os.environ) -> Path:
    base = environ.get("APPDATA")
    return (Path(base) if base else Path.home() / ".config") / "jarvis" / "settings.toml"


def load(path: Path) -> dict[str, Value]:
    try:
        found = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise SavedError(f"Cannot read {path}: {exc.strerror}.") from exc
    except ValueError as exc:  # not UTF-8, or not TOML
        raise SavedError(f"{path} is not readable as settings: {exc}") from exc
    for name, value in found.items():
        if name not in (*TEXTS, *SWITCHES):
            raise SavedError(f"{path}: there is no setting {name!r}.")
        if isinstance(value, bool) is not (name in SWITCHES) or not isinstance(value, str | bool):
            wanted = "true or false" if name in SWITCHES else 'text in "quotes"'
            raise SavedError(f"{path}: {name} must be {wanted}.")
    return found


def save(path: Path, values: Mapping[str, Value]) -> None:
    lines = [f"{name} = {_written(values[name])}" for name in (*TEXTS, *SWITCHES) if name in values]
    try:
        write_whole(path, _HEAD + "\n".join(lines) + "\n")
    except OSError as exc:
        raise SavedError(f"Cannot write {path}: {exc.strerror}.") from exc


def _written(value: Value) -> str:
    if isinstance(value, bool):
        return str(value).lower()
    if "'" not in value and value.isprintable():
        return f"'{value}'"  # as it is, so that C:\folder stays readable
    return json.dumps(value, ensure_ascii=False)  # the same escapes as TOML's
