"""The model behind the steps, and what happens when it is busy."""

from __future__ import annotations

import time
from collections.abc import Mapping
from typing import Any

import pytest

from jarvis.browser.thinker import MODELS, thinker
from jarvis.online import OnlineError

TURN: dict[str, Any] = {"role": "model", "parts": [{"functionCall": {"name": "back", "args": {}}}]}
TALK = [
    {"role": "user", "parts": [{"text": "The task"}]},
    {"role": "model", "parts": [{"functionCall": {"name": "back"}, "thoughtSignature": "mine"}]},
]


class Google:
    def __init__(self, *answers: Any) -> None:
        self.answers = list(answers)
        self.asked: list[tuple[str, Any]] = []

    def __call__(self, url: str, body: Any = None, headers: Mapping[str, str] | None = None) -> Any:
        assert headers == {"x-goog-api-key": "key"} and "key=" not in url
        self.asked.append((url.split("/")[-1].split(":")[0], body))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def said(turn: Any) -> Any:
    return {"candidates": [{"content": turn}]}


async def test_it_has_to_choose_a_step() -> None:
    google = Google(said(TURN))
    assert await thinker("key", "Rules", [{"name": "back"}], fetch=google)(TALK) == TURN
    model, body = google.asked[0]
    assert model == MODELS[0] and body["contents"][0] == TALK[0]
    assert body["toolConfig"]["functionCallingConfig"]["mode"] == "ANY"


@pytest.mark.parametrize(
    "bad",
    [
        OnlineError("busy", 503),
        OnlineError("used up", 429),
        OnlineError("no net"),
        {"candidates": []},
        said({"parts": [{"text": "Hm."}]}),
    ],
)
async def test_another_model_takes_over(bad: Any) -> None:
    google = Google(bad, said(TURN))
    assert await thinker("key", "", [], fetch=google, pause_s=0)(TALK) == TURN
    model, body = google.asked[1]
    assert model == MODELS[1]
    # Google refuses a thought of one model shown to another.
    assert body["contents"][1]["parts"][0]["thoughtSignature"] != "mine"


async def test_the_one_that_answered_is_asked_first_next_time() -> None:
    google = Google(OnlineError("busy", 503), said(TURN), said(TURN))
    think = thinker("key", "", [], fetch=google, pause_s=0)
    await think(TALK)
    await think(TALK)
    assert [model for model, _ in google.asked] == [MODELS[0], MODELS[1], MODELS[1]]


async def test_nobody_waits_for_one_that_hangs() -> None:
    def fetch(url: str, body: Any = None, headers: Any = None) -> Any:
        if MODELS[0] in url:
            time.sleep(0.5)
        return said(TURN)

    began = time.monotonic()
    assert await thinker("key", "", [], fetch=fetch, slow_s=0.05)(TALK) == TURN
    assert time.monotonic() - began < 0.4


async def test_a_wrong_key_is_not_tried_again() -> None:
    google = Google(*[OnlineError("wrong key", 400)] * 99)
    with pytest.raises(OnlineError):
        await thinker("key", "", [], fetch=google, pause_s=0)(TALK)
    assert len(google.asked) == len(MODELS)


async def test_it_gives_up_in_the_end() -> None:
    google = Google(*[OnlineError("busy", 503)] * 99)
    with pytest.raises(OnlineError, match="busy"):
        await thinker("key", "", [], fetch=google, pause_s=0)(TALK)
    assert len(google.asked) == 3 * len(MODELS)
