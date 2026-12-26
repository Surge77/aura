"""`jarvis browser`: fetches Microsoft's Playwright server and connects the user's Chrome."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

from jarvis.browser.chrome import CLI, TOKEN
from jarvis.pc import PcError
from jarvis.platform import chrome

STORE = f"https://chromewebstore.google.com/detail/{chrome.EXTENSION}"
STATUS = f"chrome-extension://{chrome.EXTENSION}/manage.html"
_FILES = ("package.json", "package-lock.json")  # with the hash of every package
_TOKEN = re.compile(r"[\w-]{20,200}")
_INSTALL_S = 300


class SetupError(Exception):
    """The message is fit to show the user."""


def default_folder(environ: Mapping[str, str] = os.environ) -> Path:
    base = environ.get("LOCALAPPDATA")
    return (Path(base) if base else Path.home() / ".local" / "share") / "jarvis" / "browser"


def ready(folder: Path, environ: Mapping[str, str] = os.environ) -> str | None:
    """The token, if everything is there."""
    token = environ.get(TOKEN) or chrome.saved_variable(TOKEN)
    return token if token and (folder / CLI).is_file() and shutil.which("node") else None


def install(folder: Path) -> None:
    node = shutil.which("node")
    npm = Path(node or "").parent / "node_modules" / "npm" / "bin" / "npm-cli.js"
    if node is None or not npm.is_file():
        raise SetupError("This needs Node.js 20 or later: https://nodejs.org")
    folder.mkdir(parents=True, exist_ok=True)
    for name in _FILES:
        shutil.copyfile(Path(__file__).with_name(name), folder / name)
    try:
        subprocess.run(  # noqa: S603 - a fixed command, and nothing of the packages runs
            [node, str(npm), "ci", "--ignore-scripts", "--no-audit", "--no-fund"],
            cwd=folder,
            check=True,
            timeout=_INSTALL_S,
            capture_output=True,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise SetupError("The Playwright server could not be fetched. Is the PC online?") from exc


def token_in(text: str) -> str:
    """Alone, or as the extension's page copies it: NAME=token."""
    token = text.strip().removeprefix(f"{TOKEN}=").strip("\"' ")
    if not _TOKEN.fullmatch(token):
        raise SetupError("That is not the token. Copy it from the page of the extension.")
    return token


def set_up(folder: Path, ask: Callable[[str], str] = input) -> int:
    try:
        if not (folder / CLI).is_file():
            print("Fetching Microsoft's Playwright server (12 MB, Apache 2.0) ...")
            install(folder)
        while not chrome.has_extension():
            chrome.show(STORE)
            ask('Click "Add to Chrome" on the page that opened, then press Enter here. ')
        chrome.show(STATUS)
        print("The page of the extension is open in Chrome. Copy the token it shows.")
        chrome.save_variable(TOKEN, token_in(ask("Paste it here and press Enter: ")))
    except (SetupError, PcError, OSError) as exc:
        print(f"jarvis: {exc}", file=sys.stderr)
        return 1
    print("Done. Start Jarvis again, with --unlimited, and ask for something on a website.")
    return 0
