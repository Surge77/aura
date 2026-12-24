"""Spike D: Jarvis's real session stack against gemini-4-live, end to end.

Unlike spikes A-C this uses the package itself (adapter, link, dispatcher, policy, READ tools on
this repository), with a speaker that records instead of playing.

Turn 1 (text): a question only a tool can answer. Passes if the model called a tool through the
gate, the labelled result went back, and the model then spoke an answer.
Turn 2 (resume): the link recycles the connection, resuming with the stored handle, then asks
something only turn 1's context can answer.
Turn 3 (audio): the model speaks a question; that audio is streamed back in real time and the
turn ended locally with audio_stream_end, exercising send_audio and end_turn.

Run: uv run python spikes/d_session_smoke.py
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any

from common import MODEL, chunks, save, to_16k

from jarvis.gate import Gate
from jarvis.policy import Policy
from jarvis.prompt import SYSTEM_INSTRUCTION
from jarvis.session.events import LinkState
from jarvis.session.orchestrator import Session
from jarvis.session.ports import State
from jarvis.tools.base import ToolRegistry
from jarvis.tools.fs import ListDir, ReadFile
from jarvis.tools.git import GitStatus
from jarvis.voice.base import Reply, TurnComplete, Usage
from jarvis.voice.gemini_live import GeminiLiveBackend, LiveSettings

ROOT = Path(__file__).resolve().parents[1]
T0 = time.perf_counter()


def ms() -> float:
    return round((time.perf_counter() - T0) * 1000, 1)


class Speaker:
    """Records the model's speech; never plays it, so `playing` stays False."""

    unplayed = 0

    def __init__(self) -> None:
        self.pcm = bytearray()
        self.chunks = 0
        self.first_ms: float | None = None

    @property
    def playing(self) -> bool:
        return False

    def play(self, pcm: bytes) -> None:
        if self.first_ms is None:
            self.first_ms = ms()
        self.pcm.extend(pcm)
        self.chunks += 1

    def flush(self) -> None: ...
    def duck(self) -> None: ...
    def unduck(self) -> None: ...

    def take(self) -> tuple[bytes, float | None]:
        out, first = bytes(self.pcm), self.first_ms
        self.pcm, self.first_ms = bytearray(), None
        return out, first


class Observer:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []
        self.said = ""
        self.heard = ""

    def on_state(self, state: State) -> None:
        self.events.append({"ms": ms(), "state": str(state)})

    def on_caption(self, who: str, text: str) -> None:
        if who == "jarvis":
            self.said += text
        else:
            self.heard += text

    def on_notice(self, text: str) -> None:
        self.events.append({"ms": ms(), "notice": text})

    def take(self) -> tuple[str, str]:
        out = (self.said.strip(), self.heard.strip())
        self.said = self.heard = ""
        return out


class Recording(GeminiLiveBackend):
    """The real adapter, logging what crosses it."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.log: list[dict[str, Any]] = []
        self.completed = 0  # turns the model finished, as opposed to turns that just stopped

    async def send_tool_result(self, call_id, name, result, how=Reply.FINAL):  # type: ignore[no-untyped-def]
        self.log.append(
            {
                "ms": ms(),
                "kind": "tool_result",
                "name": name,
                "silent": how is Reply.SILENT,
                "keys": sorted(result),
                "labelled": str(result.get("output", "")).startswith("<untrusted-data"),
                "error": result.get("error"),
            }
        )
        await super().send_tool_result(call_id, name, result, how)

    async def events(self):  # type: ignore[no-untyped-def]
        async for event in super().events():
            entry: dict[str, Any] = {"ms": ms(), "kind": type(event).__name__}
            if isinstance(event, Usage):
                entry["total"] = event.total
            if type(event).__name__ == "ToolCall":
                entry["name"] = event.name  # type: ignore[attr-defined]
                entry["args"] = dict(event.args)  # type: ignore[attr-defined]
            if type(event).__name__ != "AudioOut":
                self.log.append(entry)
            if isinstance(event, TurnComplete):
                self.completed += 1
            yield event


async def wait_for(predicate: Any, within_s: float, what: str) -> None:
    deadline = time.perf_counter() + within_s
    while not predicate():
        if time.perf_counter() > deadline:
            raise TimeoutError(f"timed out waiting for {what}")
        await asyncio.sleep(0.02)


async def answered(
    session: Session, backend: Recording, speaker: Speaker, within_s: float = 45
) -> None:
    """Wait until the model spoke a whole answer. A connection lost on the way is a failure:
    the session goes idle then too, with the answer cut short."""
    generation, before = session.link.generation, backend.completed

    def done() -> bool:
        if session.link.generation != generation:
            raise ConnectionError("the connection dropped before the answer was complete")
        return (
            speaker.chunks > 0
            and backend.completed > before
            and session.state is State.IDLE
            and session.link.state is LinkState.READY
            and not session.dispatcher.pending
        )

    await wait_for(done, within_s, "a spoken answer")
    await asyncio.sleep(1.0)  # late transcripts and usage


async def run(result: dict[str, Any]) -> None:
    policy = Policy(ROOT)
    registry = ToolRegistry()
    for tool in (ListDir(policy), ReadFile(policy), GitStatus(policy)):
        registry.register(tool)
    backend = Recording(
        registry.declarations(),
        LiveSettings(model=MODEL, system_instruction=lambda: SYSTEM_INSTRUCTION),
    )
    speaker, observer = Speaker(), Observer()
    session = Session(backend, registry, Gate(policy), speaker, observer=observer)
    await session.start()
    try:
        await wait_for(lambda: session.link.state is LinkState.READY, 30, "connect")

        # Turn 1: a tool is the only way to know.
        speaker.chunks = 0
        await session.ask(
            "Which files are in the src/jarvis/tools folder of my project? "
            "Check with your list_dir tool, then answer in one sentence."
        )
        await answered(session, backend, speaker)
        _, first = speaker.take()
        said, _ = observer.take()
        result["turn1"] = {
            "said": said,
            "first_audio_ms": first,
            "sent": list(session.dispatcher.sent),
        }

        # Turn 2: recycle (resume with the handle), then rely on turn 1's context.
        handle_before, generation = session.link.handle, session.link.generation
        session.link.recycle()
        await wait_for(
            lambda: session.link.generation > generation and session.link.state is LinkState.READY,
            30,
            "the resumed connection",
        )
        if not session.link.attempts[-1].resumed:
            raise ConnectionError("the new connection did not resume the conversation")
        speaker.chunks = 0
        await session.ask("Which folder did I just ask you about? Answer in five words or fewer.")
        await answered(session, backend, speaker)
        speaker.take()
        said, _ = observer.take()
        result["turn2"] = {"had_handle": handle_before is not None, "said": said}

        # Turn 3: real speech in, turn ended locally.
        speaker.chunks = 0
        await session.ask('Say exactly this and nothing else: "How many tools can you use?"')
        await answered(session, backend, speaker)
        question, _ = speaker.take()
        observer.take()
        speech = to_16k(question)
        speaker.chunks = 0
        session.begin_turn()
        for chunk in chunks(speech):
            await session.send_audio(chunk)
            await asyncio.sleep(0.02)  # real-time pacing, like a microphone
        ended_at = ms()
        await session.end_turn()
        await answered(session, backend, speaker)
        _, first = speaker.take()
        said, heard = observer.take()
        result["turn3"] = {
            "speech_s": round(len(speech) / 32_000, 2),
            "heard": heard,
            "said": said,
            "end_turn_to_first_audio_ms": None if first is None else round(first - ended_at, 1),
        }
    finally:
        result["connects"] = [a.__dict__ for a in session.link.attempts]
        result["log"] = backend.log
        result["states"] = observer.events
        await session.close()


def main() -> None:
    result: dict[str, Any] = {"model": MODEL}
    try:
        asyncio.run(run(result))
    except Exception as exc:  # spike: the failure is the finding, with everything seen before it
        result["error"] = f"{type(exc).__name__}: {exc}"
    path = save("d_session_smoke", result)
    for key in ("turn1", "turn2", "turn3", "connects", "error"):
        if key in result:
            print(f"{key}: {result[key]}")
    print(f"\nsaved {path}")


if __name__ == "__main__":
    main()
