"""The model that decides each step in the browser.

The voice model could do it, but every page would fill its memory, and the user could not talk with
it meanwhile. The free tier is often busy or used up, so there are several to turn to.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable, Mapping, Sequence
from functools import partial
from typing import Any, cast

from jarvis.online import Fetch, OnlineError, fetch

MODELS = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.5-flash", "gemini-2.5-flash")
URL = "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent"
TIMEOUT_S = 30.0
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
    pause_s: float = _PAUSE_S,
) -> Think:
    async def think(talk: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        problem = OnlineError("No model answered.")
        for attempt in range(_ROUNDS * len(MODELS)):
            model = MODELS[attempt % len(MODELS)]
            asked = {
                "systemInstruction": {"parts": [{"text": rules}]},
                "contents": talk if attempt == 0 else _for_another(talk),
                "tools": [{"functionDeclarations": tools}],
                "toolConfig": {"functionCallingConfig": {"mode": "ANY"}},
                "generationConfig": {"temperature": 0},
            }
            try:
                headers = {"x-goog-api-key": key}
                answer = await asyncio.to_thread(fetch, URL.format(model), asked, headers)
                turn = answer["candidates"][0]["content"]
                if any("functionCall" in part for part in turn["parts"]):
                    return cast("dict[str, Any]", turn)
                problem = OnlineError("The model chose no step.")
            except (KeyError, IndexError, TypeError):
                problem = OnlineError("The model gave no answer.")
            except OnlineError as exc:
                problem = exc
                if exc.status not in _WORTH_ANOTHER:
                    raise
            if attempt % len(MODELS) == len(MODELS) - 1:
                await asyncio.sleep(pause_s)
        raise problem

    return think


def _for_another(talk: Sequence[Mapping[str, Any]]) -> Any:
    def changed(found: dict[str, Any]) -> dict[str, Any]:
        return (
            found | {"thoughtSignature": _ANY_SIGNATURE} if "thoughtSignature" in found else found
        )

    return json.loads(json.dumps(talk), object_hook=changed)
