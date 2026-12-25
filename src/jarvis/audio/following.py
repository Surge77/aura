"""The microphone and the speaker as they come and go (ADR-0046).

PortAudio opens one device and stays with it. Headphones are unplugged, or connected at noon, and
Jarvis may have been started by Windows with no terminal to restart it from. So these streams look
again when a device is gone, and when Windows' default is another one than it was.
"""

from __future__ import annotations

from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Protocol

from jarvis.audio.devices import (
    AudioDeviceError,
    Device,
    choose,
    echo_mode,
    list_devices,
    look_again,
)
from jarvis.audio.echo import EchoMode


@dataclass(frozen=True)
class Sound:
    microphone: Device
    speaker: Device
    echo: EchoMode


def pick(microphone: str | None, speaker: str | None, echo: EchoMode | None) -> Sound:
    """What the user asked for, or Windows' defaults. Raises AudioDeviceError."""
    devices = list_devices()
    heard = choose(devices, is_input=True, wanted=microphone)
    spoken = choose(devices, is_input=False, wanted=speaker)
    return Sound(heard, spoken, echo or echo_mode(spoken))


class OneOff(Protocol):
    """Streams for devices that do not change (jarvis.audio.devices.AudioStreams)."""

    def open(self) -> float: ...

    def listen(self) -> None: ...

    def close(self) -> None: ...


class Following:
    def __init__(
        self,
        sound: Sound,
        choose_again: Callable[[], Sound],
        make: Callable[[Sound, Callable[[], None]], OneOff],  # and what to call when one is lost
        *,
        defaults: Callable[[], object],  # changes when Windows' default devices do
        changed: Callable[[Sound], None],
        on_lost: Callable[[], None],
    ) -> None:
        self._sound = sound
        self._choose_again = choose_again
        self._make = make
        self._defaults = defaults
        self._changed = changed
        self._on_lost = on_lost
        self._gone = False
        self._chosen_from = defaults()
        self._streams = make(sound, self.lost)

    @property
    def stale(self) -> bool:
        """Whether there may be something better to listen with."""
        return self._gone or self._defaults() != self._chosen_from

    def lost(self) -> None:
        """From any thread. The microphone and the speaker of a headset go together: said once."""
        if not self._gone:
            self._gone = True
            self._on_lost()

    def open(self) -> float:
        with self._doubt():
            self._renew()
            return self._streams.open()

    def listen(self) -> None:
        with self._doubt():
            self._renew()
            self._streams.listen()

    def close(self) -> None:
        self._streams.close()

    @contextmanager
    def _doubt(self) -> Generator[None]:
        """What will not open now may be there again the next time."""
        try:
            yield
        except AudioDeviceError:
            self._gone = True
            raise

    def _renew(self) -> None:
        if not self.stale:
            return
        self._streams.close()
        look_again()
        chosen_from, sound = self._defaults(), self._choose_again()
        self._streams = self._make(sound, self.lost)
        self._gone, self._chosen_from = False, chosen_from
        if sound != self._sound:
            self._sound = sound
            self._changed(sound)
