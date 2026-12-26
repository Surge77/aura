"""The model that decides each step in the browser.

The voice model could do it, but every page would fill its memory, and the user could not talk with
it meanwhile. The free tier is often busy or used up, and sometimes hangs for half a minute, so
there are several to turn to: the next is asked when one is slow, and the fastest goes first.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable, Mapping, Sequence
from functools import partial
from typing import Any, cast

from jarvis.online import Fetch, OnlineError, fetch
from jarvis.race import first_answer

MODELS: tuple[str, ...] = (
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash",
    "gemini-3.5-flash",
)
URL = "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent"
TIMEOUT_S = 12.0
SLOW_S = 2.0  # an answer takes about 1 s if the service is not busy, also for a long page
_ROUNDS = 3
_PAUSE_S = 2.0
_WORTH_ANOTHER = frozenset((None, 429, 500, 502, 503, 504))
_ANY_SIGNATURE = "skip_thought_signature_validator"  # Google's word for "another model thought it"

# What was said so far -> the model's turn. OnlineError if no model answers.
Think = Callable[[Sequence[Mapping[str, Any]]], Awaitable[dict[str, Any]]]
_fetch: Fetch = partial(fetch, timeout_s=TIMEOUT_S)


def thinker(
    key: str,
    rules: str,
    tools: Sequence[Mapping[str, Any]],
    *,
    fetch: Fetch = _fetch,
    slow_s: float = SLOW_S,
    pause_s: float = _PAUSE_S,
) -> Think:
    models = list(MODELS)  # the one that answered last comes first

    async def ask(model: str, asked: Mapping[str, Any]) -> dict[str, Any]:
        answer = await asyncio.to_thread(fetch, URL.format(model), asked, {"x-goog-api-key": key})
        try:
            turn = answer["candidates"][0]["content"]
            if not any("functionCall" in part for part in turn["parts"]):
                raise OnlineError("The model chose no step.")
        except (KeyError, IndexError, TypeError) as exc:
            raise OnlineError("The model gave no answer.") from exc
        models.remove(model)
        models.insert(0, model)
        return cast("dict[str, Any]", turn)

    async def think(talk: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        asked = {
            "systemInstruction": {"parts": [{"text": rules}]},
            "contents": _for_any(talk),
            "tools": [{"functionDeclarations": tools}],
            "toolConfig": {"functionCallingConfig": {"mode": "ANY"}},
            "generationConfig": {"temperature": 0},
        }
        problem = OnlineError("No model answered.")
        for round_ in range(_ROUNDS):
            if round_:
                await asyncio.sleep(pause_s * round_)
            try:
                return await first_answer([partial(ask, model, asked) for model in models], slow_s)
            except OnlineError as exc:
                problem = exc
                if exc.status not in _WORTH_ANOTHER:
                    break
        raise problem

    return think


def _for_any(talk: Sequence[Mapping[str, Any]]) -> Any:
    """Google refuses the thoughts of one model in the hands of another."""

    def changed(found: dict[str, Any]) -> dict[str, Any]:
        return (
            found | {"thoughtSignature": _ANY_SIGNATURE} if "thoughtSignature" in found else found
        )

    return json.loads(json.dumps(talk), object_hook=changed)
