from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from contextlib import nullcontext
from pathlib import Path

import numpy as np
import pytest

from ears_rig import LoudnessModel
from jarvis import learn_voice, my_voice
from jarvis.audio import following
from jarvis.audio.devices import Device
from jarvis.audio.model_files import ModelFilesError
from jarvis.audio.vad import WINDOW_BYTES
from jarvis.audio.voiceprint import SIZE, Floats, alike
from jarvis.learn_voice import LINES, Recorder, learn
from jarvis.my_voice import VoiceError, load, only_user, save

SECOND = 32_000


def person(number: int) -> Floats:
    voice = np.zeros(SIZE, dtype=np.float32)
    voice[number] = voice[-1 - number] = 0.5**0.5  # both networks say so
    return voice


def by_first_byte(pcm: bytes) -> Floats:
    return person(pcm[0])


def saying(*said: bytes) -> Callable[[], bytes]:
    each: Iterator[bytes] = iter(said)
    return lambda: next(each)


ME, OTHER, SHORT = bytes([1]) * 2 * SECOND, bytes([2]) * 2 * SECOND, bytes([1]) * SECOND


def test_lines_are_read_and_the_voice_is_known(capsys: pytest.CaptureFixture[str]) -> None:
    known = learn(LINES, saying(*[ME] * len(LINES), ME), by_first_byte)
    assert alike(known, person(1)) == pytest.approx(1)
    shown = capsys.readouterr().out
    assert all(line in shown for line in LINES)


def test_a_line_that_was_too_short_is_asked_again(capsys: pytest.CaptureFixture[str]) -> None:
    learn(LINES[:3], saying(ME, SHORT, ME, ME, ME), by_first_byte)
    assert "Once more" in capsys.readouterr().out


def test_a_line_of_somebody_else_is_asked_again() -> None:
    known = learn(LINES[:4], saying(ME, OTHER, ME, ME, ME, ME), by_first_byte)
    assert alike(known, person(1)) == pytest.approx(1)


def test_two_people_are_not_one_voice() -> None:
    with pytest.raises(VoiceError, match="one person"):
        learn(LINES[:4], saying(ME, OTHER, ME, ME, OTHER), by_first_byte)


def test_a_voice_that_is_not_recognised_is_not_kept() -> None:
    with pytest.raises(VoiceError, match="Nothing saved"):
        learn(LINES[:3], saying(ME, ME, ME, OTHER, OTHER, OTHER), by_first_byte)


def test_it_is_kept_as_numbers(tmp_path: Path) -> None:
    path = tmp_path / "jarvis" / "voice.json"
    assert load(path) is None
    save(path, person(7))
    known = load(path)
    assert known is not None
    assert alike(known, person(7)) == pytest.approx(1)


@pytest.mark.parametrize(
    "text",
    ["", "[]", "{}", '{"model": "other", "voice": [1.0]}', '{"voice": "abc"}', '{"voice": null}'],
)
def test_a_broken_file_does_not_make_jarvis_obey_everybody(tmp_path: Path, text: str) -> None:
    path = tmp_path / "voice.json"
    path.write_text(text)
    with pytest.raises(VoiceError, match="voice forget"):
        only_user(path, tmp_path)


def test_nor_does_a_missing_model(tmp_path: Path) -> None:
    path = tmp_path / "voice.json"
    assert only_user(path, tmp_path) is None
    save(path, person(1))
    with pytest.raises(VoiceError, match="missing"):
        only_user(path, tmp_path)


def test_it_can_be_forgotten(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "voice.json"
    save(path, person(1))
    assert learn_voice.print_voice(path) == 0
    assert "only to you" in capsys.readouterr().out
    assert learn_voice.forget_command(path) == 0
    assert my_voice.load(path) is None
    assert learn_voice.forget_command(path) == 0
    assert learn_voice.print_voice(path) == 0
    assert "whoever talks" in capsys.readouterr().out


class Streams:
    """A microphone that hears quiet, a word, quiet."""

    script = bytes([0]) * SECOND + bytes([80]) * SECOND + bytes([0]) * 2 * SECOND

    def __init__(self, *_: object, on_frame: Callable[[bytes], None], **__: object) -> None:
        self._on_frame = on_frame

    def listen(self) -> None: ...
    def close(self) -> None: ...

    def play(self) -> None:
        for i in range(0, len(self.script), 320):
            self._on_frame(self.script[i : i + 320])


@pytest.fixture
def recorder(monkeypatch: pytest.MonkeyPatch) -> tuple[Recorder, Streams]:
    made: list[Streams] = []

    def streams(*args: object, on_frame: Callable[[bytes], None], **kwargs: object) -> Streams:
        made.append(Streams(on_frame=on_frame))
        return made[0]

    devices = [Device(0, "Headset", True, True), Device(1, "Headphones", False, True)]
    monkeypatch.setattr(following, "list_devices", lambda: devices)
    monkeypatch.setattr(learn_voice, "AudioStreams", streams)
    monkeypatch.setattr(learn_voice, "Silero", LoudnessModel)
    return Recorder({}), made[0]


def test_what_is_recorded_is_what_was_said(recorder: tuple[Recorder, Streams]) -> None:
    microphone, streams = recorder
    streams.play()  # what was said before is not part of it
    with microphone:
        threading.Timer(0.2, streams.play).start()
        said = microphone.utterance()
    assert SECOND <= said.count(80) <= SECOND + WINDOW_BYTES
    assert len(said) < 1.5 * SECOND


def test_a_silent_microphone_is_said(
    recorder: tuple[Recorder, Streams], monkeypatch: pytest.MonkeyPatch
) -> None:
    microphone, streams = recorder
    monkeypatch.setattr(learn_voice, "_WAIT_S", 0.5)
    monkeypatch.setattr(Streams, "script", bytes(SECOND))
    threading.Timer(0.2, streams.play).start()
    with microphone, pytest.raises(VoiceError, match="Is Headset the right microphone"):
        microphone.utterance()


def test_the_command_says_what_is_wrong(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def no_connection(*_: object) -> None:
        raise ModelFilesError("no connection")

    monkeypatch.setattr(learn_voice, "fetch", no_connection)
    monkeypatch.setattr(learn_voice, "alone", lambda: nullcontext(True))
    voice = tmp_path / "voice.json"
    assert learn_voice.learn_command(voice, tmp_path, tmp_path / "settings.toml") == 1
    assert "no connection" in capsys.readouterr().err
    monkeypatch.setattr(learn_voice, "alone", lambda: nullcontext(False))
    assert learn_voice.learn_command(voice, tmp_path, tmp_path / "settings.toml") == 1
    assert "Close Jarvis first" in capsys.readouterr().err
    assert not voice.exists()
