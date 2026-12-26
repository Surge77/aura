"""`jarvis voice`: the user reads a few lines aloud, and Jarvis knows their voice from then on."""

from __future__ import annotations

import queue
import sys
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from jarvis import my_voice, saved
from jarvis.audio.devices import AudioDeviceError, AudioStreams, choose, echo_mode, list_devices
from jarvis.audio.echo import EchoMode, make_cleaner
from jarvis.audio.model_files import VOICE, ModelFilesError, fetch, missing
from jarvis.audio.playback import Playback
from jarvis.audio.vad import WINDOW_BYTES, WINDOW_S, Edge, Endpointer, Silero, VadSettings
from jarvis.audio.voiceprint import Floats, VoiceModel, alike, average
from jarvis.audio.whose import SPAN_S, enough
from jarvis.my_voice import VoiceError
from jarvis.platform.single import alone
from jarvis.voice.base import IN_RATE

LINES = (
    "Hey Jarvis, what is the weather going to be like tomorrow morning?",
    "Open the browser, please, and turn the volume down a little.",
    "Run all the tests again, and tell me which ones are still failing.",
    "Hey Jarvis, remind me at half past six to call my family.",
    "What did I change in this project yesterday, and why did it break?",
    "Now lean back and say this from there: close the window I do not need.",
    "Hey Jarvis, stop the music, I would like to think for a moment.",
    "This is how I talk when I am tired and do not want to speak up.",
)
_SHORTEST_S = 1.2  # of speech, or it was not the line
_ODD = 0.45  # a line less like the others than this was a door, or somebody else
_TRIES = 3
_WAIT_S = 25.0  # for the first word
_PAUSE_S = 1.0  # that ends a line: people take a breath at a comma
_LEAD_S = 0.2

Record = Callable[[], bytes]


def learn(lines: Sequence[str], record: Record, voice: Callable[[bytes], Floats]) -> Floats:
    voices = [voice(_line(number, line, record)) for number, line in enumerate(lines, 1)]
    for number in _odd(voices):
        print("\nOne did not sound like the others. Once more:")
        voices[number] = voice(_line(number + 1, lines[number], record))
    if _odd(voices):
        raise VoiceError("The lines do not sound like one person. Try again where it is quiet.")
    known = average(voices)
    print("\nNow say something else, as you would to Jarvis.")
    for _ in range(_TRIES):
        said = record()
        like, needed = alike(known, voice(_latest(said))), enough(len(_latest(said)) / 2 / IN_RATE)
        print(f"  {like:.2f} like you; {needed:.2f} is enough.")
        if like >= needed:
            return known
        print("  I would not have known you. Something longer, please.")
    raise VoiceError("Nothing saved. Try again in the place where you usually talk to Jarvis.")


def _line(number: int, line: str, record: Record) -> bytes:
    print(f"\n{number}. {line}")
    while len(said := record()) / 2 / IN_RATE < _SHORTEST_S:
        print("  That was very short. Once more, please.")
    print("  Thank you.")
    return said


def _odd(voices: Sequence[Floats]) -> list[int]:
    others = [average([*voices[:i], *voices[i + 1 :]]) for i in range(len(voices))]
    return [i for i, voice in enumerate(voices) if alike(voice, others[i]) < _ODD]


def _latest(said: bytes) -> bytes:
    """As much as Jarvis listens to before it decides."""
    return said[-round(SPAN_S * IN_RATE) * 2 :]


class Recorder:
    """The microphone as `jarvis talk` hears it, one utterance at a time."""

    def __init__(self, settings: Mapping[str, saved.Value]) -> None:
        devices = list_devices()
        wanted = {name: str(value) for name, value in settings.items()}
        microphone = choose(devices, is_input=True, wanted=wanted.get("microphone"))
        speaker = choose(devices, is_input=False, wanted=wanted.get("speaker"))
        echo = EchoMode(settings["echo"]) if "echo" in settings else echo_mode(speaker)
        playback = Playback(on_drained=lambda: None)
        self.name = microphone.name
        self._cleaner = make_cleaner(echo, playback)
        self._model = Silero()
        self._frames: queue.Queue[bytes | None] = queue.Queue()
        self._streams = AudioStreams(
            microphone,
            speaker,
            render=playback.render,
            on_frame=self._frames.put,
            on_lost=lambda: self._frames.put(None),
            raw_microphone=echo is EchoMode.CANCEL,
        )

    def __enter__(self) -> Recorder:
        self._streams.listen()
        return self

    def __exit__(self, *_: object) -> None:
        self._streams.close()

    def utterance(self) -> bytes:
        """What is said next, without the quiet around it."""
        while not self._frames.empty():
            self._frames.get()  # from before the line was shown
        self._model.reset()
        endpointer = Endpointer(VadSettings(end_silence_s=_PAUSE_S))
        windows: deque[bytes] = deque(maxlen=round(_LEAD_S / WINDOW_S))
        heard, waited, partial = list[bytes](), 0.0, bytearray()
        while True:
            partial += self._frame()
            while len(partial) >= WINDOW_BYTES:
                window = bytes(partial[:WINDOW_BYTES])
                del partial[:WINDOW_BYTES]
                edge = endpointer.feed(self._model.probability(window))
                if edge is Edge.ONSET:
                    heard = [*windows]
                if edge is Edge.END:
                    return b"".join(heard[: -round(_PAUSE_S / WINDOW_S) + 1])
                if endpointer.talking:
                    heard.append(window)
                windows.append(window)
                waited += 0 if endpointer.talking else WINDOW_S
                if waited > _WAIT_S:
                    raise VoiceError(f"I heard nothing. Is {self.name} the right microphone?")

    def _frame(self) -> bytes:
        frame = self._frames.get()
        if frame is None:
            raise VoiceError("The microphone went away.")
        return self._cleaner.clean(frame) or b""


def learn_command(path: Path, models: Path, settings: Path) -> int:
    try:
        with alone() as first:
            if not first:
                raise VoiceError("Close Jarvis first (the ring by the clock): it would answer.")
            if missing(models, VOICE):
                print(VOICE.licence)
                fetch(models, print, VOICE)
            model = VoiceModel(models)
            with Recorder(saved.load(settings)) as recorder:
                print(f"Microphone  {recorder.name}")
                print("Read each line aloud, the way you talk to Jarvis. It takes a minute.")
                known = learn(LINES, recorder.utterance, model.voice)
            my_voice.save(path, known)
    except (VoiceError, saved.SavedError, AudioDeviceError, ModelFilesError) as exc:
        print(f"jarvis: {exc}", file=sys.stderr)
        return 1
    print(f"\nJarvis knows you now, and listens to nobody else. It kept {path}, no recording.")
    print("Undo: jarvis voice forget")
    return 0


def forget_command(path: Path) -> int:
    try:
        there = my_voice.forget(path)
    except VoiceError as exc:
        print(f"jarvis: {exc}", file=sys.stderr)
        return 1
    print("Forgotten. " if there else "Jarvis did not know your voice. ", end="")
    print("It listens to whoever talks. If it is running, restart it.")
    return 0


def print_voice(path: Path) -> int:
    try:
        known = my_voice.load(path) is not None
    except VoiceError as exc:
        print(f"jarvis: {exc}", file=sys.stderr)
        return 1
    print(f"Jarvis listens only to you: {path}" if known else "Jarvis listens to whoever talks.")
    print("Change it: jarvis voice forget" if known else "Only to you: jarvis voice learn")
    return 0
