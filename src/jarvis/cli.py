"""The `jarvis` command."""

from __future__ import annotations

import argparse
import io
import logging
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from jarvis import commands, learn_voice, my_voice, projects, saved
from jarvis.app.start import start
from jarvis.audio.echo import EchoMode
from jarvis.audio.model_files import default_folder
from jarvis.audit import default_path as default_log
from jarvis.browser import setup as browser_setup
from jarvis.notes import Notes, default_path
from jarvis.platform.keys import HotkeySpec, parse_hotkey
from jarvis.talk import SetupError, TalkOptions

DEFAULT_KEY, DEFAULT_LOOK = "Ctrl+Alt+A", "Ctrl+Alt+L"
DEFAULT_APPROVE, DEFAULT_DENY = "Ctrl+Alt+Y", "Ctrl+Alt+N"


def _hotkey(text: str) -> HotkeySpec:
    try:
        return parse_hotkey(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def build_parser(settings: Mapping[str, saved.Value] | None = None) -> argparse.ArgumentParser:
    """`settings`: what `talk` starts with, unless the command line says otherwise."""
    parser = argparse.ArgumentParser(
        prog="jarvis", description="A voice assistant for your project."
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="log what happens inside")
    commands_parser = parser.add_subparsers(dest="command", required=True)

    talk_parser = commands_parser.add_parser("talk", help="start a voice session")
    talk_parser.add_argument(
        "root",
        nargs="?",
        type=commands.folder_named,
        default=".",
        help="project folder (default: this one)",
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
        "--wake",
        action=argparse.BooleanOptionalAction,
        default=False,
        help='also start when you say "Jarvis" (see jarvis wake)',
    )
    talk_parser.add_argument(
        "--full-access",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="never ask for the approval key: change files, run tests, close apps and open pages "
        "at once. Then a video, or a text Jarvis reads, can make it do these things too",
    )
    talk_parser.add_argument(
        "--unlimited",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="full access to the whole PC: any command, files anywhere, deleting, shutting down, "
        "Claude Code without questions. Only with a voice it knows (see jarvis voice)",
    )
    talk_parser.add_argument(
        "--display",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="without it, everything is shown in this window only",
    )
    talk_parser.add_argument(
        "--recordable",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="let recordings and shared screens show Jarvis's display (default: left out of them)",
    )
    talk_parser.add_argument(
        "--save", action="store_true", help='remember these options: "jarvis talk" is then enough'
    )
    talk_parser.set_defaults(**(settings or {}))
    commands_parser.add_parser("settings", help="show what jarvis talk --save has remembered")
    startup_parser = commands_parser.add_parser(
        "startup", help="start Jarvis with Windows and from the Start menu, without a terminal"
    )
    startup_parser.add_argument("switch", choices=["on", "off"])
    startup_parser.add_argument(
        "--admin",
        action="store_true",
        help="with administrator rights: Windows asks once now, and never again",
    )
    notes_parser = commands_parser.add_parser("notes", help="show what Jarvis remembers, and where")
    notes_parser.add_argument(
        "root",
        nargs="?",
        type=commands.folder_named,
        default=".",
        help="project folder (default: this one)",
    )
    projects_parser = commands_parser.add_parser(
        "projects", help="show or change which project folders Jarvis may switch between"
    )
    projects_parser.add_argument("change", nargs="?", choices=["add", "remove"])
    projects_parser.add_argument(
        "folder", nargs="?", type=lambda text: Path(text).resolve(), default="."
    )
    audit_parser = commands_parser.add_parser(
        "audit", help="show the log of what Jarvis did, or check it"
    )
    audit_parser.add_argument(
        "check", nargs="?", choices=["verify"], help="check that no line was changed or removed"
    )
    commands_parser.add_parser(
        "browser", help="connect your Chrome, for tasks on websites with --unlimited"
    )
    commands_parser.add_parser("wake", help='fetch the models that hear "Jarvis" (4.1 MB)')
    voice_parser = commands_parser.add_parser(
        "voice", help="teach Jarvis your voice: then it listens to nobody else"
    )
    voice_parser.add_argument("change", nargs="?", choices=["learn", "forget"])
    commands_parser.add_parser("devices", help="list microphones and speakers")
    latency_parser = commands_parser.add_parser("latency", help="latency numbers from a trace")
    latency_parser.add_argument("trace", type=Path, help="a file written by jarvis talk --trace")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    out: object = sys.stdout
    if isinstance(out, io.TextIOWrapper):
        out.reconfigure(errors="replace")  # captions can be in any language; some consoles cannot
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.ERROR)
    if args.command == "talk":
        return _talk(argv)
    if args.command == "settings":
        return commands.print_settings(saved.default_path())
    if args.command == "startup":
        return commands.change_startup(
            saved.default_path(), on=args.switch == "on", admin=args.admin
        )
    if args.command == "devices":
        return commands.print_devices()
    if args.command == "notes":
        return commands.print_notes(Notes(default_path(), args.root))
    if args.command == "projects":
        return commands.change_projects(projects.default_path(), args.change, args.folder)
    if args.command == "audit":
        return commands.print_audit(default_log(), check=args.check == "verify")
    if args.command == "voice":
        voice = my_voice.default_path()
        if args.change == "learn":
            models = default_folder(os.environ)
            return learn_voice.learn_command(voice, models, saved.default_path())
        forget = args.change == "forget"
        return learn_voice.forget_command(voice) if forget else learn_voice.print_voice(voice)
    if args.command == "browser":
        return browser_setup.set_up(browser_setup.default_folder())
    if args.command == "wake":
        return commands.fetch_wake_word(default_folder(os.environ))
    return commands.print_latency(args.trace)


def _talk(argv: Sequence[str] | None) -> int:
    file = saved.default_path()
    try:
        parser = build_parser(saved.load(file))
    except saved.SavedError as exc:
        print(f"jarvis: {exc}", file=sys.stderr)
        return 1
    args = parser.parse_args(argv)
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
        full_access=args.full_access or args.unlimited,
        unlimited=args.unlimited,
        display=args.display,
        in_pictures=args.recordable,
    )
    try:
        if args.save:
            saved.save(file, _to_save(args))
            print(f'Saved in {file}: from now on "jarvis talk" is enough.')
        start(options)
    except KeyboardInterrupt:
        return 0
    except (SetupError, saved.SavedError) as exc:
        print(f"jarvis: {exc}", file=sys.stderr)
        return 1
    return 0


def _to_save(args: argparse.Namespace) -> dict[str, saved.Value]:
    """All that differs from what Jarvis does anyway, and the folder. A trace is for one time."""
    usual = build_parser().parse_args(["talk"])
    values: dict[str, saved.Value] = {"root": str(args.root)}
    for name in (*saved.TEXTS, *saved.SWITCHES):
        value = getattr(args, name)
        if value is not None and value != getattr(usual, name):
            values[name] = value if isinstance(value, bool) else str(value)
    return values
