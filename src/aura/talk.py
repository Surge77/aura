"""`aura talk`: puts the real microphone, speaker, hotkey and Gemini together."""

from __future__ import annotations

import asyncio
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from aura.audio.devices import AudioDeviceError, AudioStreams, choose, echo_mode, list_devices
from aura.audio.ears import Ears, Turns
from aura.audio.echo import EchoMode, make_cleaner
from aura.audio.playback import Playback
from aura.audio.vad import Silero
from aura.audit import AuditError, AuditLog
from aura.audit import default_path as default_log
from aura.confirm import Confirmer
from aura.console import Console
from aura.conversation import Conversation
from aura.gate import Gate
from aura.notes import Notes, NotesError, default_path
from aura.platform.hotkey import Hotkey, HotkeyError, held
from aura.platform.keys import HotkeySpec
from aura.platform.shell import open_url
from aura.policy import Policy
from aura.prompt import system_instruction
from aura.session.orchestrator import Session
from aura.session.ports import Observer
from aura.tools.base import ToolRegistry
from aura.tools.fs import ListDir, ReadFile
from aura.tools.git import GitStatus
from aura.tools.notes import Forget, Remember
from aura.tools.web import OpenLink
from aura.trace import SoundWatch, Trace, TracedBackend, TracedObserver, TracedTurns
from aura.voice.base import VoiceBackend
from aura.voice.gemini_live import GeminiLiveBackend, LiveSettings


class SetupError(RuntimeError):
    """AURA cannot start. The message is fit to show the user."""


@dataclass(frozen=True)
class TalkOptions:
    root: Path
    key: HotkeySpec
    approve: HotkeySpec
    deny: HotkeySpec
    microphone: str | None = None
    speaker: str | None = None
    echo: EchoMode | None = None  # None: decide from the speaker
    trace: Path | None = None  # write a latency trace here (aura.trace)


def read_only_tools(policy: Policy) -> ToolRegistry:
    registry = ToolRegistry()
    for tool in (ListDir(policy), ReadFile(policy), GitStatus(policy)):
        registry.register(tool)
    return registry


def all_tools(policy: Policy, notes: Notes, announce: Callable[[str], None]) -> ToolRegistry:
    registry = read_only_tools(policy)
    registry.register(Remember(notes, announce))
    registry.register(Forget(notes, announce))
    registry.register(OpenLink(open_url))
    return registry


def instruction(notes: Notes, announce: Callable[[str], None]) -> str:
    """Unreadable notes are no reason not to talk, but the user should know."""
    try:
        told = notes.told()
    except NotesError as exc:
        announce(f"{exc} Going on without notes.")
        return system_instruction({})
    if notes.left_out:
        announce(f"Your notes are too long: the oldest {notes.left_out} are left out.")
    return system_instruction(told)


async def talk(options: TalkOptions) -> None:
    """Run until cancelled. Raises SetupError if it cannot start."""
    if not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
        raise SetupError("Set GEMINI_API_KEY in your environment first.")
    try:
        devices = list_devices()
        microphone = choose(devices, is_input=True, wanted=options.microphone)
        speaker = choose(devices, is_input=False, wanted=options.speaker)
    except AudioDeviceError as exc:
        raise SetupError(str(exc)) from exc
    echo = options.echo or echo_mode(speaker)

    loop = asyncio.get_running_loop()
    trace = Trace(options.trace) if options.trace else None
    console = Console(options.approve, options.deny)
    observer: Observer = console
    policy = Policy(options.root)
    notes = Notes(default_path(), options.root)
    announce = console.on_notice  # not the traced one: a trace never holds what was said
    registry = all_tools(policy, notes, announce)
    audit = AuditLog(default_log())
    gate = Gate(policy, confirmer=Confirmer(console), audit=audit, warn=announce)
    backend: VoiceBackend = GeminiLiveBackend(
        registry.declarations(),
        LiveSettings(system_instruction=lambda: instruction(notes, announce)),
    )
    if trace is not None:
        backend, observer = TracedBackend(backend, trace), TracedObserver(observer, trace)

    def drained() -> None:  # on the audio thread
        loop.call_soon_threadsafe(session.playback_drained)

    playback = Playback(on_drained=drained)
    session = Session(backend, registry, gate, playback, observer=observer)
    turns: Turns = session if trace is None else TracedTurns(session, trace)
    render = playback.render if trace is None else SoundWatch(playback.render, trace)
    ears = Ears(turns, make_cleaner(echo, playback), Silero())
    conversation = Conversation(
        session,
        playback,
        ears,
        observer,
        lambda on_frame, on_lost: AudioStreams(
            microphone,
            speaker,
            render=render,
            on_frame=on_frame,
            on_lost=on_lost,
            # On speakers, AURA's canceller works on the raw signal: a laptop array's own echo
            # canceller and noise gate in front of it made AURA hear itself (ADR-0022).
            raw_microphone=echo is EchoMode.CANCEL,
        ),
    )

    def decided(approve: bool) -> None:  # on a hotkey thread
        at = time.monotonic()
        loop.call_soon_threadsafe(lambda: gate.press(approve=approve, at=at))

    try:
        with held(
            Hotkey(options.key, conversation.press, "--key"),
            Hotkey(options.approve, lambda: decided(True), "--approve-key"),
            Hotkey(options.deny, lambda: decided(False), "--deny-key"),
        ):
            try:
                audit.append("start", project=str(options.root))
            except AuditError as exc:
                announce(f"{exc} Until that works, nothing that needs your key will be done.")
            await session.start()
            print(f"Project     {options.root}\nMicrophone  {microphone.name}")
            print(f"Speaker     {speaker.name} (echo: {echo})")
            print(f"Notes       {notes.path}\nLog         {audit.path}")
            if options.trace:
                print(f"Trace       {options.trace}")
            print(
                "Speech, notes and any file AURA reads go to Google, which may use free-tier data."
            )
            print(f"\n{options.key} to talk, and again to interrupt or stop. Ctrl+C quits.")
            print(f"When AURA asks for your key: {options.approve} allows, {options.deny} refuses.")
            await conversation.run()
    except HotkeyError as exc:
        raise SetupError(str(exc)) from exc
    finally:
        await session.close()
        if trace is not None:
            trace.close()
