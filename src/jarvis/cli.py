"""The `jarvis` command."""

from __future__ import annotations

import argparse
import io
import logging
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from jarvis import projects
from jarvis.app.start import start
from jarvis.audio.devices import list_devices
from jarvis.audio.echo import EchoMode
from jarvis.audio.wake_files import LICENCE, WakeFilesError, default_folder, fetch
from jarvis.audit import AuditError, entries, verify
from jarvis.audit import default_path as default_log
from jarvis.console import visible
from jarvis.latency import describe, summary
from jarvis.notes import Notes, NotesError, default_path
from jarvis.platform.keys import HotkeySpec, parse_hotkey
from jarvis.prompt import TITLES
from jarvis.talk import SetupError, TalkOptions
from jarvis.trace import read_trace

DEFAULT_KEY, DEFAULT_LOOK = "Ctrl+Alt+A", "Ctrl+Alt+L"
DEFAULT_APPROVE, DEFAULT_DENY = "Ctrl+Alt+Y", "Ctrl+Alt+N"
_LAST = 30  # lines of the log shown
_TELLING = ("shown", "args", "project", "size")  # what a line of the log is about, best first


def _folder(text: str) -> Path:
    path = Path(text).resolve()
    if not path.is_dir():
        raise argparse.ArgumentTypeError(f"{text!r} is not a folder")
    return path


def _hotkey(text: str) -> HotkeySpec:
    try:
        return parse_hotkey(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="jarvis", description="A voice assistant for your project."
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="log what happens inside")
    commands = parser.add_subparsers(dest="command", required=True)

    talk_parser = commands.add_parser("talk", help="start a voice session")
    talk_parser.add_argument(
        "root", nargs="?", type=_folder, default=".", help="project folder (default: this one)"
    )
    talk_parser.add_argument(
        "--key", type=_hotkey, default=DEFAULT_KEY, help=f"talk key (default: {DEFAULT_KEY})"
    )
    talk_parser.add_argument(
        "--approve-key",
        type=_hotkey,
        default=DEFAULT_APPROVE,
        help=f"allows what Jarvis asks for (default: {DEFAULT_APPROVE})",
    )
    talk_parser.add_argument(
        "--deny-key",
        type=_hotkey,
        default=DEFAULT_DENY,
        help=f"refuses it (default: {DEFAULT_DENY})",
    )
    talk_parser.add_argument(
        "--look-key",
        type=_hotkey,
        help=f"like the talk key, with a picture of the screen (default: {DEFAULT_LOOK})",
    )
    talk_parser.add_argument("--microphone", help="part of the device name (default: Windows')")
    talk_parser.add_argument("--speaker", help="part of the device name (default: Windows')")
    talk_parser.add_argument(
        "--echo",
        type=EchoMode,
        choices=list(EchoMode),
        help="how to ignore Jarvis's own voice (default: off on headphones, cancel on speakers)",
    )
    talk_parser.add_argument(
        "--trace", type=Path, help="write a latency trace (timings only, no words) to this file"
    )
    talk_parser.add_argument(
        "--wake", action="store_true", help='also start when you say "hey Jarvis" (see jarvis wake)'
    )
    talk_parser.add_argument(
        "--full-access",
        action="store_true",
        help="never ask for the approval key: change files, run tests, close apps and open pages "
        "at once. Then a video, or a text Jarvis reads, can make it do these things too",
    )
    talk_parser.add_argument(
        "--no-display", action="store_true", help="show everything in this window only"
    )
    talk_parser.add_argument(
        "--recordable",
        action="store_true",
        help="let recordings and shared screens show Jarvis's display (default: left out of them)",
    )
    notes_parser = commands.add_parser("notes", help="show what Jarvis remembers, and where")
    notes_parser.add_argument(
        "root", nargs="?", type=_folder, default=".", help="project folder (default: this one)"
    )
    projects_parser = commands.add_parser(
        "projects", help="show or change which project folders Jarvis may switch between"
    )
    projects_parser.add_argument("change", nargs="?", choices=["add", "remove"])
    projects_parser.add_argument(
        "folder", nargs="?", type=lambda text: Path(text).resolve(), default="."
    )
    audit_parser = commands.add_parser("audit", help="show the log of what Jarvis did, or check it")
    audit_parser.add_argument(
        "check", nargs="?", choices=["verify"], help="check that no line was changed or removed"
    )
    commands.add_parser("wake", help='fetch the models that hear "hey Jarvis" (3.7 MB)')
    commands.add_parser("devices", help="list microphones and speakers")
    latency_parser = commands.add_parser("latency", help="latency numbers from a trace")
    latency_parser.add_argument("trace", type=Path, help="a file written by jarvis talk --trace")
    return parser


def _print_devices() -> None:
    for title, is_input in (("Microphones", True), ("Speakers", False)):
        print(title)
        for device in list_devices():
            if device.is_input is is_input:
                print(f"  {'*' if device.is_default else ' '} {device.name}")
    print("* Windows default")


def _print_notes(notes: Notes) -> int:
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


def _projects(path: Path, change: str | None, folder: Path) -> int:
    try:
        if change == "add":
            projects.add(path, _folder(str(folder)))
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


def _print_audit(path: Path, *, check: bool) -> int:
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


def _fetch_wake_word(folder: Path) -> int:
    print(LICENCE)
    try:
        fetch(folder, print)
    except WakeFilesError as exc:
        print(f"jarvis: {exc}", file=sys.stderr)
        return 1
    print(f"They are in {folder}. Now: jarvis talk --wake")
    return 0


def _print_latency(path: Path) -> int:
    try:
        records = read_trace(path)
    except (OSError, ValueError) as exc:  # json.JSONDecodeError is a ValueError
        print(f"jarvis: cannot read {path}: {exc}", file=sys.stderr)
        return 1
    print(describe(summary(records)))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    out: object = sys.stdout
    if isinstance(out, io.TextIOWrapper):
        out.reconfigure(errors="replace")  # captions can be in any language; some consoles cannot
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.ERROR)
    if args.command == "devices":
        _print_devices()
        return 0
    if args.command == "notes":
        return _print_notes(Notes(default_path(), args.root))
    if args.command == "projects":
        return _projects(projects.default_path(), args.change, args.folder)
    if args.command == "audit":
        return _print_audit(default_log(), check=args.check == "verify")
    if args.command == "wake":
        return _fetch_wake_word(default_folder(os.environ))
    if args.command == "latency":
        return _print_latency(args.trace)
    keys = [args.key, args.approve_key, args.deny_key]
    keys += [args.look_key] if args.look_key else []  # the usual one gives way to the others
    if len(set(keys)) < len(keys):
        parser.error("the talk, look, approve and deny keys must be four different ones")
    options = TalkOptions(
        root=args.root,
        key=args.key,
        approve=args.approve_key,
        deny=args.deny_key,
        look=args.look_key or _hotkey(DEFAULT_LOOK),
        microphone=args.microphone,
        speaker=args.speaker,
        echo=args.echo,
        trace=args.trace,
        wake=args.wake,
        full_access=args.full_access,
        display=not args.no_display,
        in_pictures=args.recordable,
    )
    try:
        start(options)
    except KeyboardInterrupt:
        return 0
    except SetupError as exc:
        print(f"jarvis: {exc}", file=sys.stderr)
        return 1
    return 0
