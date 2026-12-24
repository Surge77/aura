"""Choosing devices is plain logic; opening real ones is checked by hand (no devices in CI)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
import sounddevice  # pyright: ignore[reportMissingTypeStubs]

from jarvis.audio import devices
from jarvis.audio.devices import (
    AudioDeviceError,
    AudioStreams,
    Device,
    choose,
    echo_mode,
    wasapi_settings,
)
from jarvis.audio.echo import EchoMode

HEADPHONE = Device(13, "Headphone (Realtek(R) Audio)", is_input=False, is_default=True)
SPEAKER = Device(12, "Speaker (Realtek(R) Audio)", is_input=False, is_default=False)
HEADSET_MIC = Device(14, "Headset Microphone (Realtek(R) Audio)", is_input=True, is_default=True)
ARRAY = Device(15, "Microphone Array (Intel)", is_input=True, is_default=False)
ALL = [SPEAKER, HEADPHONE, HEADSET_MIC, ARRAY]


def test_the_windows_default_unless_told_otherwise() -> None:
    assert choose(ALL, is_input=False, wanted=None) is HEADPHONE
    assert choose(ALL, is_input=True, wanted=None) is HEADSET_MIC
    assert choose(ALL, is_input=True, wanted="array") is ARRAY
    assert choose(ALL, is_input=False, wanted="SPEAKER") is SPEAKER


@pytest.mark.parametrize(
    ("devices", "wanted", "reason"),
    [
        (ALL, "usb", "no speaker matches 'usb'"),
        (ALL, "realtek", "more than one speaker matches"),
        ([SPEAKER], None, "no default speaker"),
        ([], None, "Available: none"),
    ],
)
def test_an_unclear_choice_lists_the_options(
    devices: list[Device], wanted: str | None, reason: str
) -> None:
    with pytest.raises(AudioDeviceError, match=reason):
        choose(devices, is_input=False, wanted=wanted)


@pytest.mark.parametrize(
    ("name", "mode"),
    [
        ("Headphone (Realtek(R) Audio)", EchoMode.OFF),
        ("Headset Earphone (Jabra)", EchoMode.OFF),
        ("AirPods Pro", EchoMode.OFF),
        ("Galaxy Buds2 Stereo", EchoMode.OFF),
        ("Speaker (Realtek(R) Audio)", EchoMode.CANCEL),
        ("DELL U2723QE (HDMI)", EchoMode.CANCEL),
        ("Budstone Monitor", EchoMode.CANCEL),
    ],
)
def test_echo_handling_follows_the_output(name: str, mode: EchoMode) -> None:
    assert echo_mode(Device(1, name, is_input=False, is_default=True)) is mode


def test_a_raw_stream_asks_portaudio_to_skip_the_devices_effects() -> None:
    assert wasapi_settings(raw=True)._streaminfo.streamOption == 1
    assert wasapi_settings()._streaminfo.streamOption == 0
    for settings in (wasapi_settings(), wasapi_settings(raw=True)):
        assert settings._streaminfo.version == 1  # PortAudio refuses any other version


class FakeStream:
    def __init__(self, *, extra_settings: Any, refuse_raw: bool, **_: Any) -> None:
        self.raw = extra_settings._streaminfo.streamOption == 1
        if self.raw and refuse_raw:
            raise sounddevice.PortAudioError("Incompatible host API specific stream info")
        self.latency = 0.02

    def start(self) -> None: ...

    def close(self) -> None: ...


@pytest.mark.parametrize("refuse_raw", [False, True])
def test_a_microphone_that_will_not_open_raw_opens_with_its_effects(
    monkeypatch: pytest.MonkeyPatch, refuse_raw: bool
) -> None:
    opened: list[FakeStream] = []

    def stream(**kwargs: Any) -> FakeStream:
        opened.append(FakeStream(refuse_raw=refuse_raw, **kwargs))
        return opened[-1]

    fake = SimpleNamespace(
        RawOutputStream=stream,
        RawInputStream=stream,
        PortAudioError=sounddevice.PortAudioError,
        WasapiSettings=sounddevice.WasapiSettings,
    )
    monkeypatch.setattr(devices, "_sd", fake)
    streams = AudioStreams(
        ARRAY,
        SPEAKER,
        render=bytes,
        on_frame=lambda _: None,
        on_lost=lambda: None,
        raw_microphone=True,
    )

    assert streams.open() == 0.02
    assert [s.raw for s in opened] == [False, not refuse_raw]
