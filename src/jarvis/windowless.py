"""Jarvis without a terminal: started by Windows at login, or from the Start menu (ADR-0039).

What `jarvis talk` would print has nowhere to go, and that is right: it holds what was said. Only a
reason not to start is shown, as a message, and errors are kept in a file.
"""

from __future__ import annotations

import io
import logging
import logging.handlers
import os
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from jarvis import cli
from jarvis.audio.devices import AudioDeviceError, choose, list_devices, look_again
from jarvis.platform.dialog import tell
from jarvis.platform.startup import AT_LOGIN

WAIT_S = 90.0  # Windows starts programs before a wireless headset is there
_LOOK_S = 3.0
_MAX_LOG_BYTES = 500_000


def log_path(environ: Mapping[str, str] = os.environ) -> Path:
    base = environ.get("LOCALAPPDATA")
    return (Path(base) if base else Path.home() / ".local" / "state") / "jarvis" / "errors.log"


def main(argv: Sequence[str] | None = None, *, show: Callable[[str], None] = tell) -> int:
    given = list(sys.argv[1:] if argv is None else argv)
    if AT_LOGIN in given:
        given.remove(AT_LOGIN)
        wait_for_sound()
    _log_errors(log_path())
    before, said = (sys.stdout, sys.stderr), io.StringIO()
    nowhere = Path(os.devnull).open("w", encoding="utf-8")  # noqa: SIM115 - closed below
    sys.stdout, sys.stderr = nowhere, said  # what goes wrong at the start is explained on stderr
    try:
        code = cli.main(["talk", *given])
    except SystemExit as exc:
        code = 1 if exc.code else 0
    except Exception:
        logging.getLogger(__name__).exception("Jarvis ended")
        said.write(f"Jarvis had to stop. The reason is in {log_path()}")
        code = 1
    finally:
        sys.stdout, sys.stderr = before
        nowhere.close()
    if code:
        show(_reason(said.getvalue()))
    return code


def wait_for_sound(
    *, sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic
) -> None:
    """Until there is a microphone and a speaker, or it is clear that there will be none."""
    end, looked = clock() + WAIT_S, False
    while clock() < end:
        try:
            if looked:
                look_again()
            devices = list_devices()
            for is_input in (True, False):
                choose(devices, is_input=is_input, wanted=None)
            return
        except AudioDeviceError:
            sleep(_LOOK_S)
            looked = True


def _reason(said: str) -> str:
    """The last line: argparse puts how it is used before it."""
    lines = [line for line in said.splitlines() if line.strip()]
    return (lines[-1] if lines else "Jarvis did not start.").removeprefix("jarvis: ")


def _log_errors(path: Path) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        file = logging.handlers.RotatingFileHandler(
            path, maxBytes=_MAX_LOG_BYTES, backupCount=1, encoding="utf-8", delay=True
        )
    except OSError:
        return  # it can do without
    file.setFormatter(logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s"))
    logging.basicConfig(level=logging.ERROR, handlers=[file])


if __name__ == "__main__":
    sys.exit(main())
