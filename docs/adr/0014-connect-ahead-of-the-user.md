# ADR-0014: Connect before the user speaks

- **Status:** accepted
- **Date:** 2026-12-14

## Context

Spike A: opening a Live session took **1,334–9,549 ms** across six runs on this connection. If
Jarvis connected when the hotkey is pressed, the first answer of every session would be seconds late.

## Decision

- Open the session when Jarvis starts and keep it ready, so pressing the hotkey only starts sending
  audio.
- Because the server closes a connection after 120 s without input ([ADR-0007](0007-session-lifetime.md)),
  Jarvis closes idle sessions itself at 100 s and immediately opens a fresh one (resuming with the
  stored handle), so a warm connection is always waiting.
- If the hotkey is pressed while no connection is ready (between the idle close and the new
  session, or after a network drop), microphone audio is **buffered locally** from the press, up
  to 15 s, and sent in order as soon as the session opens. Nothing the user says is lost; the reply
  is just later. Past 15 s, Jarvis says it is reconnecting and drops the oldest audio.
- Connect time is still recorded in the trace, separately from turn latency, and turns that
  waited on a connection are marked "cold", so a slow network shows up as itself and never hides
  inside the latency percentiles.

## Consequences

- An idle Jarvis holds an open WebSocket and reconnects about every 100 s. No audio is sent while
  idle, so this costs no tokens.
- On a laptop that sleeps, the first press after wake may still pay a reconnect; the trace marks
  those turns.
