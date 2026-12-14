# ADR-0014: Connect before the user speaks

- **Status:** accepted
- **Date:** 2026-12-14

## Context

Spike A: opening a Live session took **1,334–9,549 ms** across six runs on this connection. If
AURA connected when the hotkey is pressed, the first answer of every session would be seconds late.

## Decision

- Open the session when AURA starts and keep it ready, so pressing the hotkey only starts sending
  audio.
- Because the server closes a connection after 120 s without input ([ADR-0007](0007-session-lifetime.md)),
  AURA closes idle sessions itself at 100 s and immediately opens a fresh one (resuming with the
  stored handle), so a warm connection is always waiting.
- Connect time is still recorded in the trace, separately from turn latency, so a slow network
  shows up as itself.

## Consequences

- An idle AURA holds an open WebSocket and reconnects about every 100 s. No audio is sent while
  idle, so this costs no tokens.
- On a laptop that sleeps, the first press after wake may still pay a reconnect; the trace marks
  those turns.
