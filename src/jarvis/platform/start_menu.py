"""The apps in the Start menu, and opening one of them."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

from jarvis.pc import App, PcError
from jarvis.platform.shell import start

# Get-StartApps ships with Windows. Its output is fixed here: nothing the model says goes in.
_SCRIPT = (
    "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
    "ConvertTo-Json -Compress @(Get-StartApps | Select-Object Name, AppID)"
)
_TIMEOUT_S = 20


def installed_apps() -> list[App]:
    """Takes about two seconds."""
    system = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"
    powershell = system / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    try:
        done = subprocess.run(  # noqa: S603 - a fixed command by its full path
            [str(powershell), "-NoProfile", "-NonInteractive", "-Command", _SCRIPT],
            capture_output=True,
            timeout=_TIMEOUT_S,
            check=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        rows: list[dict[str, Any]] = json.loads(done.stdout.decode("utf-8-sig"))
        return [App(str(row["Name"]), str(row["AppID"])) for row in rows]
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as exc:
        raise PcError("Windows did not list the installed apps.") from exc


def launch(app: App) -> None:
    """Open an entry that `installed_apps` returned."""
    try:
        start(f"shell:AppsFolder\\{app.app_id}")  # the id is Windows' own
    except OSError as exc:
        raise PcError(f"Windows could not open {app.name}: {exc.strerror}.") from exc
