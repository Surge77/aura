"""Spike C: tool calls in a live voice session, and what barge-in does to a pending call.

Phase 1: ask (by text) for something only a tool can answer. The tool is NON_BLOCKING and
"takes" 1.5 s, so we see whether the model talks while it waits and how the result is spoken.
Phase 2: ask for the tool again, but never answer it. Instead stream speech in, as a user
interrupting would, and record whether the server sends `interrupted` and `tool_call_cancellation`.

Run: uv run --group spikes python spikes/c_tool_roundtrip.py
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from common import MODEL, OUT_RATE, base_config, chunks, client, save, to_16k
from google.genai import types

GIT_STATUS = types.FunctionDeclaration(
    name="get_git_status",
    description="Return the git status of the user's current repository.",
    behavior=types.Behavior.NON_BLOCKING,
)
FAKE_STATUS = {"branch": "main", "modified": ["src/app.py", "tests/test_app.py"], "untracked": []}
TOOL_DELAY_S = 1.5


class Log:
    """Timestamped server events for the whole session."""

    def __init__(self) -> None:
        self.t0 = time.perf_counter()
        self.events: list[dict[str, Any]] = []
        self.calls: asyncio.Queue[types.FunctionCall] = asyncio.Queue()
        self.audio = bytearray()
        self.collect_audio = False
        self.speaking = asyncio.Event()
        self.turn_done = asyncio.Event()

    def add(self, kind: str, **detail: Any) -> None:
        ms = round((time.perf_counter() - self.t0) * 1000, 1)
        self.events.append({"ms": ms, "kind": kind, **detail})

    def handle(self, msg: types.LiveServerMessage) -> None:
        sc = msg.server_content
        if sc is not None:
            if sc.model_turn and sc.model_turn.parts:
                for part in sc.model_turn.parts:
                    if part.inline_data and part.inline_data.data:
                        self.speaking.set()
                        if self.collect_audio:
                            self.audio.extend(part.inline_data.data)
                        if not self.events or self.events[-1]["kind"] != "audio":
                            self.add("audio")
            if sc.output_transcription and sc.output_transcription.text:
                self.add("said", text=sc.output_transcription.text)
            if sc.input_transcription and sc.input_transcription.text:
                self.add("heard", text=sc.input_transcription.text)
            if sc.interrupted:
                self.add("interrupted")
            if sc.turn_complete:
                self.add("turn_complete")
                self.turn_done.set()
        if msg.tool_call and msg.tool_call.function_calls:
            for fc in msg.tool_call.function_calls:
                self.add("tool_call", id=fc.id, name=fc.name)
                self.calls.put_nowait(fc)
        if msg.tool_call_cancellation:
            self.add("tool_call_cancellation", ids=msg.tool_call_cancellation.ids)


async def pump(session: Any, log: Log) -> None:
    while True:
        async for msg in session.receive():
            log.handle(msg)


async def say(session: Any, text: str) -> None:
    await session.send_client_content(
        turns=types.Content(role="user", parts=[types.Part(text=text)]), turn_complete=True
    )


async def run(log: Log) -> dict[str, Any]:
    config = base_config(tools=[types.Tool(function_declarations=[GIT_STATUS])])
    async with client().aio.live.connect(model=MODEL, config=config) as session:
        receiver = asyncio.create_task(pump(session, log))

        # Record a spoken interruption first, to reuse in phase 2.
        log.collect_audio = True
        log.add("phase", name="record_interruption")
        log.turn_done.clear()
        await say(session, 'Say exactly this and nothing else: "Wait, stop. Never mind."')
        # Wait for the whole spoken turn; a truncated recording would skew both barge-in phases.
        await asyncio.wait_for(log.turn_done.wait(), timeout=15)
        log.collect_audio = False
        interruption = to_16k(bytes(log.audio))
        log.add("recorded", seconds=round(len(log.audio) / 2 / OUT_RATE, 2))

        # Phase 1: a NON_BLOCKING call answered after a delay.
        log.add("phase", name="tool_answered")
        await say(session, "How many files are modified in my repository? Check with your tool.")
        call = await asyncio.wait_for(log.calls.get(), timeout=20)
        await asyncio.sleep(TOOL_DELAY_S)
        await session.send_tool_response(
            function_responses=[
                types.FunctionResponse(
                    id=call.id,
                    name=call.name,
                    response={"output": FAKE_STATUS},
                    scheduling=types.FunctionResponseScheduling.WHEN_IDLE,
                )
            ]
        )
        log.add("tool_response_sent", id=call.id)
        await asyncio.sleep(8)

        # Phase 2: a call left pending while the user talks over it.
        log.add("phase", name="tool_interrupted")
        await say(session, "Check the git status again with your tool, please.")
        pending = await asyncio.wait_for(log.calls.get(), timeout=20)
        log.add("barge_in_start", pending_id=pending.id)
        for chunk in chunks(interruption):
            await session.send_realtime_input(
                audio=types.Blob(data=chunk, mime_type="audio/pcm;rate=16000")
            )
            await asyncio.sleep(0.02)
        await session.send_realtime_input(audio_stream_end=True)
        log.add("barge_in_end")
        await asyncio.sleep(8)

        # Phase 3: interrupt while the model is mid-sentence.
        log.add("phase", name="speech_interrupted")
        log.speaking.clear()
        await say(session, "Count slowly from one to twenty, one number per breath.")
        await asyncio.wait_for(log.speaking.wait(), timeout=20)
        await asyncio.sleep(1.5)  # let it get a few numbers in
        log.add("barge_in_start")
        for chunk in chunks(interruption):
            await session.send_realtime_input(
                audio=types.Blob(data=chunk, mime_type="audio/pcm;rate=16000")
            )
            await asyncio.sleep(0.02)
        await session.send_realtime_input(audio_stream_end=True)
        log.add("barge_in_end")
        await asyncio.sleep(8)

        receiver.cancel()
        return {"model": MODEL, "tool_delay_s": TOOL_DELAY_S, "events": log.events}


def main() -> None:
    log = Log()
    try:
        result = asyncio.run(run(log))
    except Exception as exc:  # spike: the failure is the finding, with everything seen before it
        result = {"model": MODEL, "error": f"{type(exc).__name__}: {exc}", "events": log.events}
    path = save("c_tool_roundtrip", result)
    for event in result.get("events", [result]):
        print(event)
    print(f"\nsaved {path}")


if __name__ == "__main__":
    main()
