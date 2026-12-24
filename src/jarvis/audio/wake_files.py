"""Fetches the networks that hear "hey jarvis", once, when the user asks for them (ADR-0037).

They are not part of Jarvis: their licence forbids commercial use. What arrives must be exactly the
files this was tested with, so it does not matter who answers for the address.
"""

from __future__ import annotations

import contextlib
import hashlib
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from jarvis.audio.wake import EMBEDDING_FILE, MEL_FILE, WORD_FILE

SOURCE = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/"
LICENCE = """\
The models that hear "hey jarvis" are openWakeWord's, by David Scripka: CC BY-NC-SA 4.0.
That allows personal use, not commercial use. https://creativecommons.org/licenses/by-nc-sa/4.0/"""
_TIMEOUT_S = 20.0  # without a single byte
_PARTIAL = 206  # the server's answer to a request for the rest
_CHUNK = 65_536


@dataclass(frozen=True)
class File:
    name: str
    size: int
    sha256: str


FILES = (
    File(MEL_FILE, 1_087_958, "ba2b0e0f8b7b875369a2c89cb13360ff53bac436f2895cced9f479fa65eb176f"),
    File(
        EMBEDDING_FILE,
        1_326_578,
        "70d164290c1d095d1d4ee149bc5e00543250a7316b59f31d056cff7bd3075c1f",
    ),
    File(WORD_FILE, 1_271_370, "94a13cfe60075b132f6a472e7e462e8123ee70861bc3fb58434a73712ee0d2cb"),
)


class WakeFilesError(RuntimeError):
    """The files could not be fetched. The message is fit to show the user."""


def default_folder(environ: Mapping[str, str]) -> Path:
    base = environ.get("LOCALAPPDATA")
    return (Path(base) if base else Path.home() / ".local" / "share") / "jarvis" / "models"


def missing(folder: Path, files: tuple[File, ...] = FILES) -> list[File]:
    """Also those that are there, but are not what they should be."""
    return [file for file in files if not _is(file, folder / file.name)]


def fetch(
    folder: Path,
    tell: Callable[[str], None],
    *,
    source: str = SOURCE,
    files: tuple[File, ...] = FILES,
) -> None:
    for file in missing(folder, files):
        tell(f"{file.name} ({file.size / 1e6:.1f} MB)")
        partial = folder / f"{file.name}.part"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            _download(source + file.name, partial, file.size)
            if not _is(file, partial):
                raise WakeFilesError(f"{file.name} is not the file that was expected. Not used.")
            partial.replace(folder / file.name)
        except OSError as exc:  # also urllib's own errors
            raise WakeFilesError(f"Could not fetch {file.name}: {exc}. Try again.") from exc
        finally:
            with contextlib.suppress(OSError):  # the next try writes over it
                partial.unlink(missing_ok=True)


def _download(address: str, to: Path, size: int) -> None:
    """Goes on where it stopped if the connection stalls, as long as that gets it further."""
    to.unlink(missing_ok=True)
    have = 0
    while True:
        problem: OSError | None = None
        try:
            _continue(address, to, have, size)
        except OSError as exc:
            problem = exc
        before, have = have, to.stat().st_size if to.exists() else 0
        if have >= size:
            return
        if have <= before:
            raise problem or OSError("the connection ended too early")


def _continue(address: str, to: Path, have: int, size: int) -> None:
    request = urllib.request.Request(address)  # noqa: S310 - ours, https
    if have:
        request.add_header("Range", f"bytes={have}-")
    with urllib.request.urlopen(request, timeout=_TIMEOUT_S) as answer:  # noqa: S310
        goes_on = answer.status == _PARTIAL
        left = size + 1 - (have if goes_on else 0)  # one too many shows that it is another file
        with to.open("ab" if goes_on else "wb") as out:
            while left > 0 and (part := answer.read1(min(_CHUNK, left))):
                out.write(part)
                left -= len(part)


def _is(file: File, path: Path) -> bool:
    try:
        if path.stat().st_size != file.size:
            return False
        return hashlib.sha256(path.read_bytes()).hexdigest() == file.sha256
    except OSError:
        return False
