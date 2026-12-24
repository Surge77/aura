# ADR-0001: Use `gemini-4-live` as the voice model

- **Status:** accepted
- **Date:** 2026-12-14

## Context

Jarvis has to answer out loud in under a second, be interruptible mid-sentence, and call tools while
it talks. A chained pipeline (speech-to-text → LLM → text-to-speech) typically spends 1–2 s per
turn before any tuning, and interruption has to be coordinated across three streams by hand.
Speech-to-speech models do all three in one stream.

Candidates checked on 2026-12-14 ([research](../RESEARCH.md#1-the-voice-model)):

| | Audio $/1M tokens (in / out) | Free tier | Async tools | Barge-in |
|---|---|---|---|---|
| `gemini-4-live` | 3 / 12 | yes (65k TPM) | yes, default | server-side |
| `gpt-realtime-2` | 32 / 64 | no | yes | server-side |
| chained STT/LLM/TTS | varies | varies | n/a | build it yourself |

## Decision

Use `gemini-4-live` through the Live API, with the model ID pinned in config.
`gemini-2.5-flash-native-audio-preview-12-2025` is the configured fallback if the newer model
misbehaves or its quota runs out. Both were listed by this machine's API key on 2026-12-14.

Start with `thinking_level` MINIMAL (fastest, and the only level where tools can be synchronous);
raise it per request only if the task suite shows a gain worth the latency.

## Consequences

- Development costs $0 on the free tier; the paid rate is about $0.023 per minute of talking.
- Free-tier content may be used by Google. See [ADR-0006](0006-on-demand-screen.md) for how that
  limits the screen feature.
- Google's API reference still labels the Live API "preview". Pinning the model and SDK, and
  keeping all `google-genai` code in one adapter, limits the blast radius of a breaking change.
- Proactive audio is always on for this model: it may choose not to answer audio that is not
  addressed to it. That helps with background speech, and has to be accounted for in tests.

## Alternatives considered

- **OpenAI Realtime:** about 5x the token price and no free tier. Kept possible behind the
  `VoiceBackend` protocol ([ADR-0002](0002-own-pipeline-not-a-framework.md)).
- **Chained pipeline:** most control and every vendor swappable, but the latency budget is spent
  before the model has thought about anything.
