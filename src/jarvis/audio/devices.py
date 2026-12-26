"""Audio devices and the two streams Jarvis opens on them. The only module importing sounddevice.

WASAPI only: it lists each physical device once and gives 10 ms blocks at about 25 ms latency.
Windows converts between the device's own rate and Jarvis's 16 kHz in and 24 kHz out.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import sounddevice  # pyright: ignore[reportMissingTypeStubs]  # ships no types

from jarvis.audio.echo import FRAME_S, EchoMode
from jarvis.voice.base import IN_RATE, OUT_RATE

log = logging.getLogger(__name__)

_sd: Any = sounddevice
_IN, _OUT = "in", "out"
_RAW = 1  # PortAudio's eStreamOptionRaw: no Windows or driver effects on the stream
_ON_EARS = re.compile(r"head(?:phone|set)|ear(?:phone|bud|pod)|air ?pod|\bbuds\d*\b", re.IGNORECASE)


class AudioDeviceError(RuntimeError):
    """No usable device, or it would not open. The message is fit to show the user."""


@dataclass(frozen=True)
class Device:
    index: int
    name: str
    is_input: bool
    is_default: bool

    @property
    def on_ears(self) -> bool:
        """Headphones or a headset: the microphone will not hear it."""
        return _ON_EARS.search(self.name) is not None


def look_again() -> None:
    """PortAudio lists the devices once: this makes it list them anew. Only without open streams."""
    try:
        _sd._terminate()
        _sd._initialize()
    except _sd.PortAudioError as exc:
        raise AudioDeviceError(f"Windows does not list its audio devices: {exc}.") from exc


def list_devices() -> list[Device]:
    apis: list[dict[str, Any]] = list(_sd.query_hostapis())
    wasapi = next((i for i, api in enumerate(apis) if "WASAPI" in api["name"]), None)
    if wasapi is None:
        return []
    defaults = {apis[wasapi]["default_input_device"], apis[wasapi]["default_output_device"]}
    return [
        Device(d["index"], d["name"], d["max_input_channels"] > 0, d["index"] in defaults)
        for d in _sd.query_devices()
        if d["hostapi"] == wasapi
    ]


def choose(devices: list[Device], *, is_input: bool, wanted: str | None) -> Device:
    """The device whose name contains `wanted`, or the Windows default."""
    kind = "microphone" if is_input else "speaker"
    candidates = [d for d in devices if d.is_input is is_input]
    if wanted is None:
        matches = [d for d in candidates if d.is_default]
    else:
        matches = [d for d in candidates if wanted.lower() in d.name.lower()]
    if len(matches) == 1:
        return matches[0]
    names = ", ".join(d.name for d in candidates) or "none"
    if wanted is None:
        raise AudioDeviceError(f"Windows has no default {kind}. Available: {names}.")
    problem = "more than one" if matches else "no"
    raise AudioDeviceError(f"{problem} {kind} matches {wanted!r}. Available: {names}.")


def wasapi_settings(*, raw: bool = False) -> Any:
    """Shared mode, converted to Jarvis's rates by Windows; `raw` also skips the device's effects.

    Laptop microphone arrays (Intel Smart Sound and the like) run their own echo canceller and
    noise gate, which delete anything the laptop plays: fine for a person, fatal for a test that
    plays the user's voice from the same speakers. sounddevice has no switch for raw streams, so
    this sets PortAudio's field directly (sounddevice is pinned).
    """
    settings = _sd.WasapiSettings(auto_convert=True)
    if raw:
        settings._streaminfo.streamOption = _RAW
    return settings


def echo_mode(speaker: Device) -> EchoMode:
    """How to keep this output out of the microphone (ADR-0004)."""
    return EchoMode.OFF if speaker.on_ears else EchoMode.CANCEL


class AudioStreams:
    """The microphone and the speaker, open only while a conversation is.

    `listen` opens the microphone alone, to wait for the wake word; `open` then adds the speaker and
    leaves the microphone running, so that nothing said in between is lost.

    All three callbacks run on audio threads and must return quickly.
    """

    def __init__(
        self,
        microphone: Device,
        speaker: Device,
        *,
        render: Callable[[int], bytes],
        on_frame: Callable[[bytes], None],
        on_lost: Callable[[], None],
        raw_microphone: bool = False,
    ) -> None:
        self._raw_microphone = raw_microphone
        self._microphone = microphone
        self._speaker = speaker
        self._render = render
        self._on_frame = on_frame
        self._on_lost = on_lost
        self._streams: dict[str, Any] = {}

    def open(self) -> float:
        """Start what is not running yet; returns the output latency in seconds."""
        if _OUT in self._streams:
            raise RuntimeError("the audio streams are already open")
        try:
            output = self._start(_OUT, _sd.RawOutputStream, self._speaker, OUT_RATE, self._write)
            if _IN not in self._streams:
                self._open_microphone()
        except _sd.PortAudioError as exc:
            self.close()
            raise AudioDeviceError(
                f"could not open {self._speaker.name} and {self._microphone.name}: {exc}. Check "
                "that they are plugged in and that Windows lets desktop apps use the microphone."
            ) from exc
        return float(output.latency)

    def listen(self) -> None:
        """The microphone alone."""
        self._stop(_OUT)
        if _IN in self._streams:
            return
        try:
            self._open_microphone()
        except _sd.PortAudioError as exc:
            self.close()
            raise AudioDeviceError(f"could not open {self._microphone.name}: {exc}.") from exc

    def _open_microphone(self) -> None:
        kind, device = _sd.RawInputStream, self._microphone
        if self._raw_microphone:
            try:
                self._start(_IN, kind, device, IN_RATE, self._read, raw=True)
                return
            except _sd.PortAudioError:
                log.warning("%s does not open raw; using its own effects", self._microphone.name)
        self._start(_IN, kind, device, IN_RATE, self._read)

    def close(self) -> None:
        self._stop(_OUT)
        self._stop(_IN)

    def _stop(self, which: str) -> None:
        stream = self._streams.pop(which, None)  # taken out first: this end is ours
        if stream is not None:
            stream.close()

    def _start(
        self,
        which: str,
        kind: Any,
        device: Device,
        rate: int,
        callback: Callable[..., None],
        raw: bool = False,
    ) -> Any:
        stream = kind(
            device=device.index,
            samplerate=rate,
            channels=1,
            dtype="int16",
            blocksize=int(rate * FRAME_S),
            latency="low",
            callback=callback,
            finished_callback=lambda: self._finished(which),
            extra_settings=wasapi_settings(raw=raw),
        )
        try:
            stream.start()
        except _sd.PortAudioError:
            stream.close()
            raise
        self._streams[which] = stream
        return stream

    def _write(self, out: Any, frames: int, time: Any, status: Any) -> None:
        out[:] = self._render(frames)

    def _read(self, data: Any, frames: int, time: Any, status: Any) -> None:
        self._on_frame(bytes(data))

    def _finished(self, which: str) -> None:
        if which in self._streams:  # not closed by us: the device went away
            self._on_lost()
