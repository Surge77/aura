"""Spike A: can this machine's key hold a spoken round trip with gemini-4-live, and how fast?

No microphone needed. Turn 1 asks the model (by text) to speak a question out loud. That audio,
resampled to 16 kHz, is streamed back as if it were the user speaking, paced in real time. Turn 2
is the model's spoken answer to its own question, so the audio-in path is exercised with real
speech.

Measures: connect time, text-in -> first audio, end of user audio -> first audio, transcripts,
token usage, and any quota or protocol errors.

Run: uv run --group spikes python spikes/a_live_roundtrip.py
"""

from __future__ import annotations

import asyncio
import os
import platform
import time

from common import MODEL, Turn, base_config, chunks, client, observe, save, to_16k
from google.genai import types

QUESTION = "What is seven times six?"
# AURA_SPIKE_STREAM_END=1: send audio_stream_end right after speech (client-side end of turn).
STREAM_END = os.environ.get("AURA_SPIKE_STREAM_END") == "1"


async def run() -> dict[str, object]:
    result: dict[str, object] = {
        "model": MODEL,
        "python": platform.python_version(),
        "audio_stream_end": STREAM_END,
    }
    t_connect = time.perf_counter()
    async with client().aio.live.connect(model=MODEL, config=base_config()) as session:
        result["connect_ms"] = round((time.perf_counter() - t_connect) * 1000, 1)

        # Turn 1: text in, audio out.
        prompt = f'Say exactly this sentence and nothing else: "{QUESTION}"'
        t1 = Turn(t0=time.perf_counter())
        await session.send_client_content(
            turns=types.Content(role="user", parts=[types.Part(text=prompt)]), turn_complete=True
        )
        async for msg in session.receive():
            observe(t1, msg)
        result["turn1_text_in"] = t1.summary()

        # Turn 2: the spoken question goes back in as real-time audio, while a receiver runs
        # concurrently so the first reply chunk is timestamped when it arrives.
        speech = to_16k(bytes(t1.audio))
        t2 = Turn(t0=time.perf_counter())

        async def receive() -> None:
            async for msg in session.receive():
                observe(t2, msg)

        receiver = asyncio.create_task(receive())
        for chunk in chunks(speech):
            await session.send_realtime_input(
                audio=types.Blob(data=chunk, mime_type="audio/pcm;rate=16000")
            )
            await asyncio.sleep(0.02)  # real-time pacing, like a microphone
        t2.t0 = time.perf_counter()  # end of the spoken question
        if STREAM_END:
            # Client says "speech is over" instead of waiting for server-side silence detection.
            await session.send_realtime_input(audio_stream_end=True)
        # Trailing silence (up to 3 s) so server-side voice detection sees the end of speech.
        for chunk in chunks(b"\x00\x00" * 48_000):
            if receiver.done() or t2.first_audio_ms is not None:
                break
            await session.send_realtime_input(
                audio=types.Blob(data=chunk, mime_type="audio/pcm;rate=16000")
            )
            await asyncio.sleep(0.02)
        await asyncio.wait_for(receiver, timeout=30)
        result["turn2_audio_in"] = t2.summary()
        result["note_turn2"] = (
            "t0 = end of spoken question; first_audio_ms includes the server's end-of-speech wait"
        )
    return result


def main() -> None:
    try:
        result = asyncio.run(run())
    except Exception as exc:  # spike: record the failure itself as the finding
        result = {"model": MODEL, "error": f"{type(exc).__name__}: {exc}"}
    path = save("a_live_roundtrip", result, mode="stream_end" if STREAM_END else "server_vad")
    for key, value in result.items():
        print(f"{key}: {value}")
    print(f"\nsaved {path}")


if __name__ == "__main__":
    main()
