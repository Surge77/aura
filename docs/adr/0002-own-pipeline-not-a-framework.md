# ADR-0002: Build a small asyncio pipeline instead of using a voice-agent framework

- **Status:** accepted
- **Date:** 2026-12-14

## Context

Pipecat and LiveKit Agents both support Gemini Live. They save the work of wiring audio to a model,
but Jarvis's headline numbers are latency spans that have to be timestamped at exact points (last
voiced frame, first byte received, first sample played). Inside a framework those points sit in
its code, not ours.

Specifics found during research:

- Pipecat's local audio transport uses PyAudio with no echo cancellation, and echo cancellation is
  a milestone-1 requirement ([ADR-0004](0004-echo-cancellation.md)).
- LiveKit Agents is built around rooms and a media server; Jarvis is one process on one machine.

## Decision

Use the `google-genai` SDK directly, behind a small `VoiceBackend` protocol
(`jarvis/voice/base.py`) with one real adapter (`gemini_live.py`) and one scripted fake (`fake.py`)
for tests. The session orchestrator, audio I/O and tools are plain asyncio.

## Consequences

- Every timestamp in the latency trace is placed by Jarvis's own code, so the numbers are
  explainable line by line.
- Jarvis owns reconnection, resumption, interruption and playback flushing. That is more code, and
  it is exactly the code worth showing.
- A second backend (OpenAI Realtime) means one more adapter, not a rewrite.
- Echo cancellation can still come from LiveKit's *library* (its WebRTC audio module) without
  adopting its agent framework.

## Alternatives considered

- **Pipecat:** fastest start; loses control of the measured points and has no local AEC.
- **LiveKit Agents:** strong for telephony and rooms; too much infrastructure for one desktop.
