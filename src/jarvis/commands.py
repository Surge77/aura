"""What the `jarvis` commands other than `talk` do. Each returns the exit code."""

from __future__ import annotations

import argparse
import sys
from importlib.util import find_spec
from pathlib import Path

from jarvis import projects, saved
from jarvis.audio.devices import list_devices
from jarvis.audio.model_files import WAKE, ModelFilesError, fetch
from jarvis.audit import AuditError, entries, verify
from jarvis.console import visible
from jarvis.latency import describe, summary
from jarvis.notes import Notes, NotesError
from jarvis.platform import admin as administrator
from jarvis.platform import startup
from jarvis.prompt import TITLES
from jarvis.trace import read_trace

_LAST = 30  # lines of the log shown
_TELLING = ("shown", "args", "project", "size")  # what a line of the log is about, best first
_ICON = Path(__file__).parent / "app" / "jarvis.ico"
_NOT_SAVED = "Nothing saved yet. Add --save to the jarvis talk you use, and it is remembered."


def folder_named(text: str) -> Path:
    path = Path(text).resolve()
    if not path.is_dir():
        raise argparse.ArgumentTypeError(f"{text!r} is not a folder")
    return path


def print_devices() -> int:
    for title, is_input in (("Microphones", True), ("Speakers", False)):
        print(title)
        for device in list_devices():
            if device.is_input is is_input:
                print(f"  {'*' if device.is_default else ' '} {device.name}")
    print("* Windows default")
    return 0


def print_notes(notes: Notes) -> int:
    try:
        told = notes.told()
    except NotesError as exc:
        print(f"jarvis: {exc}", file=sys.stderr)
        return 1
    print(notes.path)
    for about, lines in told.items():
        if lines:
            print(f"\n{TITLES[about]}")
            print("\n".join(f"  - {line}" for line in lines))
    if not any(told.values()):
        print('Nothing yet. Say "remember that ..." in a conversation.')
    if notes.left_out:
        print(f"\nToo long: Jarvis is not told the oldest {notes.left_out}.")
    return 0


def change_projects(path: Path, change: str | None, folder: Path) -> int:
    try:
        if change == "add":
            projects.add(path, folder_named(str(folder)))
        elif change == "remove":
            projects.remove(path, folder)
        folders = projects.listed(path)
    except (projects.ProjectsError, argparse.ArgumentTypeError) as exc:
        print(f"jarvis: {exc}", file=sys.stderr)
        return 1
    print(path)
    for listed in folders:
        print(f"  {listed}{'' if listed.is_dir() else '  (not there)'}")
    if not folders:
        print("Empty. Allow a folder with: jarvis projects add FOLDER")
    return 0


def print_audit(path: Path, *, check: bool) -> int:
    try:
        report, logged = verify(path), list(entries(path))
    except AuditError as exc:
        print(f"jarvis: {exc}", file=sys.stderr)
        return 1
    print(path)
    if not check:
        for entry in logged[-_LAST:]:
            what = next((entry[key] for key in _TELLING if entry.get(key)), "")
            line = f"{entry.get('time')}  {entry.get('event'):<11} {entry.get('tool', '')}  {what}"
            print(visible(line.rstrip()))
    for problem in report.problems:
        print(f"PROBLEM: {problem}")
    if check and not report.problems:
        print(f"{report.lines} lines, unbroken. Lines cut off the end would not show.")
    return 1 if report.problems else 0


def fetch_wake_word(folder: Path) -> int:
    print(WAKE.licence)
    try:
        fetch(folder, print, WAKE)
    except ModelFilesError as exc:
        print(f"jarvis: {exc}", file=sys.stderr)
        return 1
    print(f"They are in {folder}. Now: jarvis talk --wake")
    return 0


def print_latency(path: Path) -> int:
    try:
        records = read_trace(path)
    except (OSError, ValueError) as exc:  # json.JSONDecodeError is a ValueError
        print(f"jarvis: cannot read {path}: {exc}", file=sys.stderr)
        return 1
    print(describe(summary(records)))
    return 0


def print_settings(path: Path) -> int:
    try:
        values = saved.load(path)
    except saved.SavedError as exc:
        print(f"jarvis: {exc}", file=sys.stderr)
        return 1
    print(path)
    for name, value in values.items():
        print(f"  {name:<12} {value}")
    if not values:
        print(_NOT_SAVED)
    command = startup.command_at_login()
    if administrator.is_on():
        command = "yes, with administrator rights"
    print(f"With Windows: {command or 'no (jarvis startup on)'}")
    return 0


def change_startup(path: Path, *, on: bool, admin: bool = False) -> int:
    try:
        if not on:
            startup.turn_off()
            if administrator.is_on():
                administrator.turn_off()
            print("Jarvis does not start with Windows any more, and is out of the Start menu.")
            return 0
        if "root" not in saved.load(path):  # else it would open on whatever folder Windows is in
            print(f"jarvis: {_NOT_SAVED}", file=sys.stderr)
            return 1
        if find_spec("PySide6") is None:
            print("jarvis: This needs the display: uv sync --extra hud", file=sys.stderr)
            return 1
        startup.turn_on(_ICON, at_login=not admin)
        if admin:
            print("Windows asks now if PowerShell may make changes. Say yes: it is for Jarvis.")
            administrator.turn_on(startup.program(), startup.arguments(startup.AT_LOGIN))
        elif administrator.is_on():
            administrator.turn_off()  # else there would be two of them at login
    except (saved.SavedError, startup.StartupError, administrator.AdminError) as exc:
        print(f"jarvis: {exc}", file=sys.stderr)
        return 1
    print(
        "Jarvis starts with Windows from now on, and is in the Start menu. It has no window: look"
    )
    print("for the ring in the tray, where you can also quit it. Undo: jarvis startup off")
    return 0
