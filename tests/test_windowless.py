"""Started by Windows: nobody sees a terminal."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from jarvis import cli, windowless
from jarvis.audio.devices import AudioDeviceError, Device
from jarvis.talk import SetupError, TalkOptions

DEVICES = [Device(0, "Microphone", True, True), Device(1, "Speakers", False, True)]


@pytest.fixture(autouse=True)
def folders(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(windowless, "_log_errors", lambda _: None)  # pyright: ignore


def test_what_was_said_goes_nowhere(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def start(options: TalkOptions) -> None:
        print("user: a secret")

    monkeypatch.setattr(cli, "start", start)
    shown: list[str] = []
    assert windowless.main([], show=shown.append) == 0
    assert shown == []
    assert capsys.readouterr() == ("", "")
    assert sys.stdout is not None


@pytest.mark.parametrize(
    ("argv", "failure", "reason"),
    [
        ([], SetupError("Set GEMINI_API_KEY first."), "Set GEMINI_API_KEY first."),
        (["--key", "a"], None, "needs at least one of Ctrl"),
        ([], RuntimeError("private"), "The reason is in"),
    ],
)
def test_why_it_did_not_start_is_shown(
    monkeypatch: pytest.MonkeyPatch, argv: list[str], failure: Exception | None, reason: str
) -> None:
    def start(options: TalkOptions) -> None:
        if failure is not None:
            raise failure

    monkeypatch.setattr(cli, "start", start)
    shown: list[str] = []
    assert windowless.main(argv, show=shown.append) == 1
    assert len(shown) == 1
    assert reason in shown[0]
    assert "\n" not in shown[0] and "private" not in shown[0]


def test_at_login_it_waits_for_a_headset(monkeypatch: pytest.MonkeyPatch) -> None:
    now, looks = [0.0], [DEVICES[:1], DEVICES[:1], DEVICES]
    again: list[float] = []

    def sleep(seconds: float) -> None:
        now[0] += seconds

    monkeypatch.setattr(windowless, "list_devices", lambda: looks.pop(0))
    monkeypatch.setattr(windowless, "look_again", lambda: again.append(now[0]))
    windowless.wait_for_sound(sleep=sleep, clock=lambda: now[0])
    assert looks == []
    assert len(again) == 2

    def nothing() -> list[Device]:
        raise AudioDeviceError("no")

    monkeypatch.setattr(windowless, "list_devices", nothing)
    windowless.wait_for_sound(sleep=sleep, clock=lambda: now[0])  # it gives up: talk says why
    assert now[0] >= windowless.WAIT_S
