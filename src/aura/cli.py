"""The `aura` command."""

from __future__ import annotations

import argparse
import asyncio
import io
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from aura.audio.devices import list_devices
from aura.audio.echo import EchoMode
from aura.latency import describe, summary
from aura.notes import Notes, NotesError, default_path
from aura.platform.keys import HotkeySpec, parse_hotkey
from aura.prompt import TITLES
from aura.talk import SetupError, TalkOptions, talk
from aura.trace import read_trace

DEFAULT_KEY = "Ctrl+Alt+A"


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
    parser = argparse.ArgumentParser(prog="aura", description="A voice assistant for your project.")
    parser.add_argument("-v", "--verbose", action="store_true", help="log what happens inside")
    commands = parser.add_subparsers(dest="command", required=True)

    talk_parser = commands.add_parser("talk", help="start a voice session")
    talk_parser.add_argument(
        "root", nargs="?", type=_folder, default=".", help="project folder (default: this one)"
    )
    talk_parser.add_argument(
        "--key", type=_hotkey, default=DEFAULT_KEY, help=f"talk key (default: {DEFAULT_KEY})"
    )
    talk_parser.add_argument("--microphone", help="part of the device name (default: Windows')")
    talk_parser.add_argument("--speaker", help="part of the device name (default: Windows')")
    talk_parser.add_argument(
        "--echo",
        type=EchoMode,
        choices=list(EchoMode),
        help="how to ignore AURA's own voice (default: off on headphones, cancel on speakers)",
    )
    talk_parser.add_argument(
        "--trace", type=Path, help="write a latency trace (timings only, no words) to this file"
    )
    notes_parser = commands.add_parser("notes", help="show what AURA remembers, and where")
    notes_parser.add_argument(
        "root", nargs="?", type=_folder, default=".", help="project folder (default: this one)"
    )
    commands.add_parser("devices", help="list microphones and speakers")
    latency_parser = commands.add_parser("latency", help="latency numbers from a trace")
    latency_parser.add_argument("trace", type=Path, help="a file written by aura talk --trace")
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
        print(f"aura: {exc}", file=sys.stderr)
        return 1
    print(notes.path)
    for about, lines in told.items():
        if lines:
            print(f"\n{TITLES[about]}")
            print("\n".join(f"  - {line}" for line in lines))
    if not any(told.values()):
        print('Nothing yet. Say "remember that ..." in a conversation.')
    if notes.left_out:
        print(f"\nToo long: AURA is not told the oldest {notes.left_out}.")
    return 0


def _print_latency(path: Path) -> int:
    try:
        records = read_trace(path)
    except (OSError, ValueError) as exc:  # json.JSONDecodeError is a ValueError
        print(f"aura: cannot read {path}: {exc}", file=sys.stderr)
        return 1
    print(describe(summary(records)))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    out: object = sys.stdout
    if isinstance(out, io.TextIOWrapper):
        out.reconfigure(errors="replace")  # captions can be in any language; some consoles cannot
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.ERROR)
    if args.command == "devices":
        _print_devices()
        return 0
    if args.command == "notes":
        return _print_notes(Notes(default_path(), args.root))
    if args.command == "latency":
        return _print_latency(args.trace)
    options = TalkOptions(args.root, args.key, args.microphone, args.speaker, args.echo, args.trace)
    try:
        asyncio.run(talk(options))
    except KeyboardInterrupt:
        return 0
    except SetupError as exc:
        print(f"aura: {exc}", file=sys.stderr)
        return 1
    return 0
