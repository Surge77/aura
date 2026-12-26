"""What `jarvis talk` prints when it is ready: what it uses, and what the user should know."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from jarvis.audio.following import Sound

if TYPE_CHECKING:
    from jarvis.talk import TalkOptions

_FULL = "Full access: Jarvis acts without asking. Everything it does is in the log."
_UNLIMITED = """\
No limits: Jarvis runs any command on this PC without asking, and can change, delete and send
things. Everything it does is in the log; deleted files are in the Recycle Bin."""


@dataclass(frozen=True)
class Files:
    notes: Path
    log: Path


def print_start(
    options: TalkOptions, sound: Sound, files: Files, *, one_voice: bool, look: bool
) -> None:
    print(f"Project     {options.root}\nMicrophone  {sound.microphone.name}")
    print(f"Speaker     {sound.speaker.name} (echo: {sound.echo})")
    print(f"Listens to  {'you only' if one_voice else 'whoever talks (jarvis voice)'}")
    print(f"Notes       {files.notes}\nLog         {files.log}")
    if options.trace:
        print(f"Trace       {options.trace}")
    print(
        "What you say, notes, pictures and files Jarvis reads go to Google. "
        "On the free tier, Google may use them."
    )
    print(f"\n{options.key} to talk, and again to interrupt or stop. Ctrl+C quits.")
    if options.wake:
        print('Or say "Jarvis": the microphone is always open for that. What it hears')
        print("stays on this PC until you say it; the 1.5 seconds before then go along.")
    if look:
        print(f"{options.look} to talk about what is on the screen: it sends one picture.")
    if options.unlimited:
        print(_UNLIMITED)
    elif options.full_access:
        print(_FULL)
    else:
        print(f"When Jarvis asks: {options.approve} allows, {options.deny} refuses.")
