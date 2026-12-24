# ADR-0007: Hide the Live API's connection limits behind resumption

- **Status:** accepted
- **Date:** 2026-12-14

## Context

Live API limits ([research](../RESEARCH.md#live-api-facts-that-shape-the-design-google-docs)):

- One WebSocket connection lives about **10 minutes**.
- A session is capped at **15 minutes** audio-only without context-window compression.
- **120 seconds** with no client input after setup closes the socket, with no warning.
- The server sends `goAway` (with `timeLeft`) before a planned disconnect, and
  `sessionResumptionUpdate` handles that stay valid for **2 hours**. A handle is not resumable
  while a tool call or generation is in progress.

An assistant that forgets the conversation every ten minutes is not much of one.

## Decision

- Always connect with **sliding-window context compression** and **session resumption** enabled.
- Keep the most recent handle whose `resumable` flag was true.
- On `goAway`: let the current turn finish if `timeLeft` allows, then reconnect with the handle.
- On an unexpected close: reconnect with the handle, with exponential backoff and a cap; after the
  cap, tell the user out loud (or on the HUD) and drop to idle.
- After **100 s** of silence, close cleanly rather than let the server drop the socket at 120 s,
  and **immediately** open a fresh connection with the handle, so a warm one is always waiting
  ([ADR-0014](0014-connect-ahead-of-the-user.md)).
- Every reconnect is a trace event, so the latency report can show whether one landed mid-turn.

## Consequences

- Conversations can run for hours of wall-clock time across many connections.
- Compression drops the oldest context; a long session may forget its start. That is accepted for
  v1 and will show up in the task suite if it matters.
- Reconnect logic is tested against the scripted fake backend (`goAway`, abrupt close,
  non-resumable handle), not against the live service.

## Update, 24 December 2026: when the service refuses to resume

After a network failure the service may think for a while that the old connection is alive, and it refuses
the handle: "session is already connected to an existing client". In `bench/long_session.py` five tries in
40 s were refused; then Jarvis began anew, without a word of what had been said, and without saying so.

So after two refusals it begins anew at once. The new conversation first gets a record of the last 6,000
characters that were said, as something to know, not to answer. Jarvis keeps that in memory only, and
forgets it when a new conversation is wanted. A line that is down is no refusal: then the handle is tried
to the last round, as before. What is lost is what the tools had returned.
If Jarvis had read a planted text out loud, that comes back in the record, marked as one, and no longer
as untrusted data; the gate decides about actions as always.
