"""The networks in a row. The real ones are not in this repository (ADR-0037): `bench/wake.py`
measures those, and the shapes they need are checked here."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from jarvis.audio import wake
from jarvis.audio.wake import STEP_BYTES, WakeWord


class Network:
    def __init__(self, name: str, takes: tuple[int, ...], *, hears: bool = True) -> None:
        self.name, self.takes, self.hears = name, takes, hears
        self.given: Any = None

    def get_inputs(self) -> list[Any]:
        return [SimpleNamespace(name=self.name)]

    def run(self, _: None, inputs: dict[str, Any]) -> list[Any]:
        self.given = inputs[self.name]
        assert self.given.shape == self.takes
        assert self.given.dtype == np.float32
        loud = float(self.given.max())
        if self.name == "sound":
            return [np.full((1, 1, 8, 32), 20.0 if loud > 1000 else -20.0, np.float32)]
        if self.name == "rows":
            return [np.full((1, 1, 1, 96), loud, np.float32)]
        return [np.array([[0.9 if self.hears and self.given.min() > 3 else 0.1]], np.float32)]


@pytest.fixture(params=[wake.WORD_FILE, *wake.NAME_FILES])
def word(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> WakeWord:
    """One of the three hears the name; the others never do."""
    surest = request.param
    networks = {
        wake.MEL_FILE: Network("sound", (1, 1760)),
        wake.EMBEDDING_FILE: Network("rows", (1, 76, 32, 1)),
        **{
            name: Network("embeddings", (1, 16, 96), hears=name == surest)
            for name in (wake.WORD_FILE, *wake.NAME_FILES)
        },
    }
    monkeypatch.setattr(wake, "_load", lambda path: networks[path.name])  # pyright: ignore
    return WakeWord(Path("models"))


LOUD = b"\x00\x40" * (STEP_BYTES // 2)


def test_the_score_is_about_the_last_sixteen_steps(word: WakeWord) -> None:
    assert [word.score(LOUD) > 0.5 for _ in range(17)] == [False] * 15 + [True] * 2


def test_sound_comes_in_pieces_of_any_length(word: WakeWord) -> None:
    sound = LOUD * 16
    pieces = [sound[at : at + 320] for at in range(0, len(sound), 320)]
    heard = [word.hear(piece) for piece in pieces]
    assert heard == [False] * (len(pieces) - 1) + [True]
    word.reset()
    assert word.hear(sound)  # all at once


def test_after_a_reset_the_past_does_not_count(word: WakeWord) -> None:
    word.hear(LOUD * 15 + b"\x00\x40")
    word.reset()
    assert not word.hear(LOUD * 15)
