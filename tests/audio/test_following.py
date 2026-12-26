from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from jarvis.audio import following
from jarvis.audio.devices import AudioDeviceError, Device
from jarvis.audio.echo import EchoMode
from jarvis.audio.following import Following, Sound, pick

LAPTOP = Sound(Device(0, "Array", True, True), Device(1, "Speakers", False, True), EchoMode.CANCEL)
HEADSET = Sound(
    Device(2, "Headset", True, True), Device(3, "Headphones", False, True), EchoMode.OFF
)


class Streams:
    def __init__(self, sound: Sound, lost: Callable[[], None]) -> None:
        self.sound, self.lost = sound, lost
        self.log: list[str] = []
        self.broken = False

    def open(self) -> float:
        if self.broken:
            raise AudioDeviceError("will not open")
        self.log.append("open")
        return 0.1

    def listen(self) -> None:
        self.log.append("listen")

    def close(self) -> None:
        self.log.append("close")


class Desk:
    """A laptop, and what is plugged into it."""

    def __init__(self) -> None:
        self.there: Sound | None = LAPTOP
        self.default = "laptop"
        self.made: list[Streams] = []
        self.changes: list[Sound] = []
        self.lost = 0
        self.streams = Following(
            LAPTOP,
            self.choose,
            self.make,
            defaults=lambda: self.default,
            changed=self.changes.append,
            on_lost=self.on_lost,
        )

    def choose(self) -> Sound:
        if self.there is None:
            raise AudioDeviceError("nothing there")
        return self.there

    def make(self, sound: Sound, lost: Callable[[], None]) -> Streams:
        self.made.append(Streams(sound, lost))
        return self.made[-1]

    def on_lost(self) -> None:
        self.lost += 1


@pytest.fixture
def desk(monkeypatch: pytest.MonkeyPatch) -> Desk:
    monkeypatch.setattr(following, "look_again", lambda: None)
    return Desk()


def test_the_same_devices_are_kept(desk: Desk) -> None:
    desk.streams.listen()
    assert desk.streams.open() == 0.1
    desk.streams.close()
    assert desk.made[0].log == ["listen", "open", "close"]
    assert len(desk.made) == 1
    assert not desk.streams.stale


def test_another_default_is_used_the_next_time(desk: Desk) -> None:
    desk.streams.listen()
    desk.there, desk.default = HEADSET, "headset"
    assert desk.streams.stale
    desk.streams.listen()
    assert desk.made[0].log == ["listen", "close"]
    assert desk.made[1].sound is HEADSET
    assert desk.changes == [HEADSET]
    assert not desk.streams.stale


def test_a_headset_that_goes_is_said_once(desk: Desk) -> None:
    desk.made[0].lost()  # its microphone
    desk.made[0].lost()  # and its speaker
    assert desk.lost == 1
    desk.streams.listen()
    assert len(desk.made) == 2
    assert desk.changes == []  # they are the same again
    desk.made[1].lost()
    assert desk.lost == 2


def test_it_looks_until_there_is_one(desk: Desk) -> None:
    desk.there = None
    desk.streams.lost()
    for _ in range(2):
        with pytest.raises(AudioDeviceError):
            desk.streams.listen()
    desk.there = LAPTOP
    desk.streams.listen()
    assert desk.made[-1].log == ["listen"]
    assert not desk.streams.stale


def test_one_that_does_not_open_is_looked_for_again(desk: Desk) -> None:
    desk.made[0].broken = True
    with pytest.raises(AudioDeviceError):
        desk.streams.open()
    assert desk.streams.open() == 0.1
    assert len(desk.made) == 2


@pytest.mark.parametrize(
    ("asked", "sound"),
    [
        ((None, None, None), LAPTOP),
        (("head", "head", None), HEADSET),
        ((None, None, EchoMode.HALF_DUPLEX), None),
    ],
)
def test_the_user_can_choose(
    monkeypatch: pytest.MonkeyPatch, asked: tuple[Any, Any, Any], sound: Sound | None
) -> None:
    headset = [Device(2, "Headset", True, False), Device(3, "Headphones", False, False)]
    devices = [LAPTOP.microphone, LAPTOP.speaker, *headset]
    monkeypatch.setattr(following, "list_devices", lambda: devices)
    found = pick(*asked)
    if sound is None:
        assert found.echo is EchoMode.HALF_DUPLEX
    else:
        assert (found.speaker.name, found.echo) == (sound.speaker.name, sound.echo)
