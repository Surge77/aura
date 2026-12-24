"""Where speech starts and stops: the timing rules with plain numbers, the model with speech."""

from __future__ import annotations

import hashlib
from importlib import resources

import numpy as np
import pytest

from jarvis.audio.vad import MODEL_FILE, WINDOW, WINDOW_S, Edge, Endpointer, Silero, VadSettings
from speech import at_microphone_rate, frames, load, silence


def edges(scores: list[float], settings: VadSettings | None = None) -> list[tuple[int, Edge]]:
    endpointer = Endpointer(settings)
    found = ((i, endpointer.feed(score)) for i, score in enumerate(scores))
    return [(i, edge) for i, edge in found if edge is not None]


def test_speech_starts_after_three_windows_and_ends_after_the_silence() -> None:
    found = edges([0.0] * 5 + [0.9] * 20 + [0.0] * 20)

    assert found == [(7, Edge.ONSET), (36, Edge.END)]  # 12 windows of silence: 0.38 s


def test_a_click_is_not_speech() -> None:
    assert edges([0.0] * 3 + [0.9] * 2 + [0.0] * 20) == []


def test_a_short_pause_does_not_end_the_turn() -> None:
    assert edges([0.9] * 10 + [0.0] * 11 + [0.9] * 10) == [(2, Edge.ONSET)]


def test_a_soft_syllable_keeps_the_turn_going() -> None:
    assert edges([0.9] * 10 + [0.4] * 30) == [(2, Edge.ONSET)]  # 0.4 would not start one


def test_reset_forgets_an_utterance_under_way() -> None:
    endpointer = Endpointer()
    for _ in range(5):
        endpointer.feed(0.9)
    assert endpointer.talking

    endpointer.reset()
    assert not endpointer.talking


def test_the_model_finds_a_spoken_question() -> None:
    question = at_microphone_rate(load("question"))
    audio = np.concatenate([silence(1), question, silence(1)])
    model = Silero()

    found = edges([model.probability(w) for w in frames(audio, WINDOW)])

    assert [edge for _, edge in found] == [Edge.ONSET, Edge.END]
    onset_s, end_s = (i * WINDOW_S for i, _ in found)
    assert onset_s == pytest.approx(1.1, abs=0.15)
    assert end_s == pytest.approx(1 + len(question) / 16_000 + 0.2, abs=0.25)


def test_the_model_ignores_noise() -> None:
    model = Silero()

    assert max(model.probability(w) for w in frames(silence(2, noise=300), WINDOW)) < 0.3


def test_the_model_refuses_a_window_of_the_wrong_size() -> None:
    with pytest.raises(ValueError, match="512 samples"):
        Silero().probability(b"\0" * 100)


def test_the_vendored_model_is_the_published_one() -> None:
    data = resources.files("jarvis.audio").joinpath("models", MODEL_FILE).read_bytes()
    readme = resources.files("jarvis.audio").joinpath("models", "README.md").read_text("utf-8")

    assert hashlib.sha256(data).hexdigest() in readme
