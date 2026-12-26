"""`jarvis talk`: puts the real microphone, speaker, hotkey and Gemini together."""

from __future__ import annotations

import asyncio
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from jarvis.app.view import Controls, Everywhere, Place, Watching
from jarvis.audio.devices import AudioDeviceError, AudioStreams
from jarvis.audio.ears import Ears, Turns
from jarvis.audio.echo import EchoMode, make_cleaner
from jarvis.audio.following import Following, Sound, pick
from jarvis.audio.model_files import WAKE, default_folder, missing
from jarvis.audio.playback import Playback
from jarvis.audio.standby import Standby
from jarvis.audio.vad import Silero
from jarvis.audio.wake import WakeWord
from jarvis.audit import AuditError, AuditLog
from jarvis.audit import default_path as default_log
from jarvis.browser.start import errands_in_chrome
from jarvis.claude_code import installed
from jarvis.confirm import Confirmer
from jarvis.console import Console
from jarvis.conversation import Conversation
from jarvis.gate import Gate
from jarvis.greeting import Files, print_start
from jarvis.look import Eye
from jarvis.my_voice import VoiceError, only_user
from jarvis.my_voice import default_path as default_voice
from jarvis.notes import default_path
from jarvis.platform.hotkey import Hotkey, HotkeyError, held
from jarvis.platform.keys import HotkeySpec
from jarvis.platform.rest import locked
from jarvis.platform.single import alone
from jarvis.platform.sound import default_devices
from jarvis.platform.windows_pc import WindowsPc
from jarvis.projects import default_path as default_projects
from jarvis.prompt import instruction
from jarvis.saved import default_path as default_settings
from jarvis.second_look import second_look
from jarvis.session.orchestrator import Session
from jarvis.session.ports import Observer
from jarvis.session.settings import SessionSettings
from jarvis.timers import default_path as default_timers
from jarvis.timers import local_now
from jarvis.toolbox import Desk
from jarvis.tools.structure import traverse
from jarvis.trace import SoundWatch, Trace, TracedBackend, TracedObserver, TracedTurns
from jarvis.voice.base import OUT_RATE, VoiceBackend
from jarvis.voice.gemini_live import GeminiLiveBackend, LiveSettings


class SetupError(RuntimeError):
    """Jarvis cannot start. The message is fit to show the user."""


@dataclass(frozen=True)
class TalkOptions:
    root: Path
    key: HotkeySpec
    approve: HotkeySpec
    deny: HotkeySpec
    look: HotkeySpec
    microphone: str | None = None
    speaker: str | None = None
    echo: EchoMode | None = None  # None: decide from the speaker
    trace: Path | None = None  # write a latency trace here (jarvis.trace)
    display: bool = True  # if its library is installed
    wake: bool = False  # "Jarvis" starts a conversation, like the talk key
    full_access: bool = False  # nothing waits for the approval key
    unlimited: bool = False  # and nothing on the PC is out of reach; needs full_access
    in_pictures: bool = False  # whether pictures and recordings of the screen show the display


def waiting_for_name() -> Standby:
    folder = default_folder(os.environ)
    if missing(folder, WAKE):
        raise SetupError('Run "jarvis wake" first: it fetches what hears "Jarvis".')
    return Standby(WakeWord(folder), Silero())


async def talk(options: TalkOptions, eyes: Watching | None = None) -> None:
    """Run until cancelled. Raises SetupError if it cannot start. `eyes`: the display, if any."""
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        raise SetupError("Set GEMINI_API_KEY in your environment first.")
    with alone() as first:
        if not first:
            raise SetupError("Jarvis is running already. Its ring is in the tray, by the clock.")
        await _talk(options, eyes, key)


async def _talk(options: TalkOptions, eyes: Watching | None, key: str) -> None:
    choose_again = partial(pick, options.microphone, options.speaker, options.echo)
    try:
        sound = choose_again()
    except AudioDeviceError as exc:
        raise SetupError(str(exc)) from exc
    standby = waiting_for_name() if options.wake else None
    try:
        whose = only_user(default_voice(), default_folder(os.environ))
    except VoiceError as exc:
        raise SetupError(str(exc)) from exc
    if options.unlimited and whose is None:
        raise SetupError(
            "Without limits, Jarvis must obey nobody else. Teach it your voice first: "
            "jarvis voice learn"
        )

    loop = asyncio.get_running_loop()
    trace = Trace(options.trace) if options.trace else None
    console = Console(options.approve, options.deny)
    shown: Place = console if eyes is None else Everywhere(console, eyes)
    observer: Observer = shown
    announce = shown.on_notice  # not the traced one: a trace never holds what was said
    if whose is not None:
        whose.tell = announce
    pc = WindowsPc()
    try:
        links = traverse(os.environ)
    except ValueError as exc:
        raise SetupError(str(exc)) from exc
    audit = AuditLog(default_log())
    eye = Eye(pc, audit, lambda text: loop.call_soon_threadsafe(announce, text) and None)
    look_again = second_look(lambda: session.link.said, key) if options.unlimited else None
    desk = Desk(
        options.root,
        pc,
        announce,
        notes=default_path(),
        projects=default_projects(),
        settings=default_settings(),
        timers=default_timers(),
        traverse=links,
        full_access=options.full_access,
        unlimited=options.unlimited,
        eye=eye,
        search_key=os.environ.get("TAVILY_API_KEY"),
        claude=installed(),
        errands=errands_in_chrome(audit, key, look_again) if options.unlimited else None,
    )
    registry = desk.tools()
    full = options.full_access
    gate = Gate(
        desk.policy,
        confirmer=Confirmer(shown),
        audit=audit,
        warn=announce,
        full_access=full,
        voice=lambda: whose.last if whose else None,
        second_look=look_again,
    )
    backend: VoiceBackend = GeminiLiveBackend(
        registry.declarations(),
        LiveSettings(
            system_instruction=lambda: instruction(
                desk.notes,
                desk.policy.project_root.name,
                announce,
                full_access=full,
                unlimited=options.unlimited,
            )
        ),
    )
    if trace is not None:
        backend, observer = TracedBackend(backend, trace), TracedObserver(observer, trace)

    def drained() -> None:  # on the audio thread
        loop.call_soon_threadsafe(session.playback_drained)

    playback = Playback(on_drained=drained)
    session = Session(
        backend,
        registry,
        gate,
        playback,
        observer=observer,
        settings=SessionSettings(knows_voice=whose is not None),
    )
    turns: Turns = session if trace is None else TracedTurns(session, trace)
    render = playback.render if trace is None else SoundWatch(playback.render, trace)
    ears = Ears(turns, make_cleaner(sound.echo, playback), Silero(), whose=whose)

    def changed(now: Sound) -> None:
        ears.use(make_cleaner(now.echo, playback))
        announce(f"Now with {now.microphone.name} and {now.speaker.name}.")

    def streams(on_frame: Callable[[bytes], None], on_lost: Callable[[], None]) -> Following:
        return Following(
            sound,
            choose_again,
            lambda now, lost: AudioStreams(
                now.microphone,
                now.speaker,
                render=render,
                on_frame=on_frame,
                on_lost=lost,
                # On speakers, Jarvis's canceller works on the raw signal: a laptop array's own echo
                # canceller and noise gate in front of it made Jarvis hear itself (ADR-0022).
                raw_microphone=now.echo is EchoMode.CANCEL,
            ),
            defaults=default_devices,
            changed=changed,
            on_lost=on_lost,
        )

    conversation = Conversation(
        session,
        playback,
        ears,
        observer,
        streams,
        standby=standby,
        locked=locked,
    )

    def decided(approve: bool) -> None:  # on a hotkey thread
        at = time.monotonic()
        loop.call_soon_threadsafe(lambda: gate.press(approve=approve, at=at))

    running = asyncio.current_task()

    def end() -> None:  # from the tray
        if running is not None:
            loop.call_soon_threadsafe(running.cancel)

    def clicked(number: int, approve: bool) -> None:  # on the thread of the display
        at = time.monotonic()
        loop.call_soon_threadsafe(click, number, approve, at)

    def click(number: int, approve: bool, at: float) -> None:
        # The card may still show a request that is over, while the next one is already open.
        if eyes is not None and eyes.asks(number):
            gate.press(approve=approve, at=at)
        else:
            announce("That request is over.")

    def look() -> None:  # on the hotkey thread: what the user sees now, not a moment later
        conversation.look(eye.look)

    try:
        with held(
            Hotkey(options.key, conversation.press, "--key"),
            Hotkey(options.approve, lambda: decided(True), "--approve-key"),
            Hotkey(options.deny, lambda: decided(False), "--deny-key"),
            if_free=Hotkey(options.look, look, "--look-key"),
        ) as no_look:
            try:
                audit.append("start", project=str(options.root))
            except AuditError as exc:
                announce(f"{exc} Until that works, nothing that needs your key will be done.")
            desk.menu.preload()
            desk.restore_timers()
            await session.start()
            print_start(
                options,
                sound,
                Files(desk.notes.path, audit.path),
                one_voice=whose is not None,
                look=no_look is None,
            )
            if no_look:
                announce(f"No look key: {no_look}")
            if eyes is not None:
                eyes.unplayed_s = lambda: playback.unplayed / (OUT_RATE * 2)
                eyes.ready(
                    Controls(
                        talk=conversation.press,
                        decide=clicked,
                        quit=end,
                        level_db=lambda: (playback if playback.playing else ears).level_db,
                        talk_key=str(options.key),
                        approve_key=str(options.approve),
                        deny_key=str(options.deny),
                        by_voice=lambda: conversation.by_voice,
                    )
                )
            await conversation.run()
    except HotkeyError as exc:
        raise SetupError(str(exc)) from exc
    finally:
        if kept := desk.timers.stop():
            now = local_now()
            listed = "; ".join(f"{timer.label} at {timer.when(now)}" for timer in kept)
            announce(f"These ring only while Jarvis runs, or when it next starts: {listed}")
        await session.close()
        await desk.aclose()
        if trace is not None:
            trace.close()
