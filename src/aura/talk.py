"""`aura talk`: puts the real microphone, speaker, hotkey and Gemini together."""

from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass
from pathlib import Path

from aura.audio.devices import AudioDeviceError, AudioStreams, choose, echo_mode, list_devices
from aura.audio.ears import Ears, Turns
from aura.audio.echo import EchoMode, make_cleaner
from aura.audio.playback import Playback
from aura.audio.vad import Silero
from aura.conversation import Conversation
from aura.platform.hotkey import Hotkey, HotkeyError
from aura.platform.keys import HotkeySpec
from aura.policy import Policy
from aura.prompt import SYSTEM_INSTRUCTION
from aura.session.orchestrator import Session
from aura.session.ports import Observer, State
from aura.tools.base import ToolRegistry
from aura.tools.fs import ListDir, ReadFile
from aura.tools.git import GitStatus
from aura.trace import SoundWatch, Trace, TracedBackend, TracedObserver, TracedTurns
from aura.voice.base import VoiceBackend
from aura.voice.gemini_live import GeminiLiveBackend, LiveSettings


class SetupError(RuntimeError):
    """AURA cannot start. The message is fit to show the user."""


@dataclass(frozen=True)
class TalkOptions:
    root: Path
    key: HotkeySpec
    microphone: str | None = None
    speaker: str | None = None
    echo: EchoMode | None = None  # None: decide from the speaker
    trace: Path | None = None  # write a latency trace here (aura.trace)


class Console:
    """Prints states, captions and notices."""

    def __init__(self) -> None:
        self._speaker: str | None = None  # whose caption line is open

    def on_state(self, state: State) -> None:
        self._line(f"[{state}]")

    def on_notice(self, text: str) -> None:
        self._line(f"! {text}")

    def on_caption(self, who: str, text: str) -> None:
        if who != self._speaker:
            self._line(f"{who}: ", end="")
            self._speaker = who
        print(text, end="", flush=True)

    def _line(self, text: str, end: str = "\n") -> None:
        if self._speaker is not None:
            print()
            self._speaker = None
        print(text, end=end, flush=True)


def read_only_tools(policy: Policy) -> ToolRegistry:
    registry = ToolRegistry()
    for tool in (ListDir(policy), ReadFile(policy), GitStatus(policy)):
        registry.register(tool)
    return registry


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
    console: Observer = Console()
    policy = Policy(options.root)
    registry = read_only_tools(policy)
    backend: VoiceBackend = GeminiLiveBackend(
        registry.declarations(), LiveSettings(system_instruction=SYSTEM_INSTRUCTION)
    )
    if trace is not None:
        backend, console = TracedBackend(backend, trace), TracedObserver(console, trace)

    def drained() -> None:  # on the audio thread
        loop.call_soon_threadsafe(session.playback_drained)

    playback = Playback(on_drained=drained)
    session = Session(backend, registry, policy, playback, observer=console)
    turns: Turns = session if trace is None else TracedTurns(session, trace)
    render = playback.render if trace is None else SoundWatch(playback.render, trace)
    ears = Ears(turns, make_cleaner(echo, playback), Silero())
    conversation = Conversation(
        session,
        playback,
        ears,
        console,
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
    hotkey = Hotkey(options.key, conversation.press)
    try:
        hotkey.start()
    except HotkeyError as exc:
        if trace is not None:
            trace.close()
        raise SetupError(str(exc)) from exc
    try:
        await session.start()
        print(f"Project     {options.root}\nMicrophone  {microphone.name}")
        print(f"Speaker     {speaker.name} (echo: {echo})")
        if options.trace:
            print(f"Trace       {options.trace}")
        print("Speech and any file AURA reads go to Google, which may use free-tier data.")
        print(f"\nPress {options.key} and talk. Press it again to interrupt or stop. Ctrl+C quits.")
        await conversation.run()
    finally:
        hotkey.stop()
        await session.close()
        if trace is not None:
            trace.close()
