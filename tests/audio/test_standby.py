"""What happens to the sound while Jarvis waits for its name."""

from __future__ import annotations

from jarvis.audio.standby import KEPT_S, Standby

FRAME = 320
QUIET, TALK, NAME = b"\x01" * FRAME, b"\x5a" * FRAME, b"\x5b" * FRAME


class ByLoudness:
    def probability(self, window: bytes) -> float:
        return window[-1] / 100

    def reset(self) -> None: ...


class Word:
    """Says yes once it was given 200 ms of NAME."""

    def __init__(self) -> None:
        self.heard = b""
        self.resets = 0

    def hear(self, pcm: bytes) -> bool:
        self.heard += pcm
        return self.heard.count(NAME) >= 20

    def reset(self) -> None:
        self.heard = b""
        self.resets += 1


def feed(standby: Standby, frame: bytes, seconds: float) -> list[bytes]:
    for _ in range(round(seconds * 100)):
        if said := standby.hear(frame):
            return said
    return []


def test_silence_does_not_reach_the_networks() -> None:
    word = Word()
    assert feed(Standby(word, ByLoudness()), QUIET, 5) == []
    assert word.heard == b""


def test_they_get_what_was_said_from_a_little_before_it_was_noticed() -> None:
    word = Word()
    standby = Standby(word, ByLoudness())
    feed(standby, QUIET, 2)
    feed(standby, TALK, 0.3)
    assert word.heard.startswith(QUIET * 40)
    assert word.heard.endswith(TALK * 30)
    feed(standby, QUIET, 0.8)  # a pause between two words
    assert word.resets == 0
    feed(standby, QUIET, 0.5)
    assert word.heard == b""  # over: the next words are judged by themselves


def test_the_words_are_handed_over_and_forgotten() -> None:
    word = Word()
    standby = Standby(word, ByLoudness())
    feed(standby, TALK, 10)
    said = feed(standby, NAME, 1)
    assert len(said) == round(KEPT_S * 100)  # not the ten seconds before
    assert said[-20:] == [NAME] * 20
    assert feed(standby, QUIET, 3) == []
