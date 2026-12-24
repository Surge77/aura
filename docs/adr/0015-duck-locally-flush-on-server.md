# ADR-0015: Duck playback on local voice onset, flush on the server's word

- **Status:** accepted; stage two is now the local detector's confirmation ([ADR-0022](0022-jarvis-marks-the-users-turns.md))
- **Date:** 2026-12-14

## Context

Spike C: from the moment the user starts talking over Jarvis to the server's `interrupted` event
took **554–1,181 ms**. If Jarvis only stopped talking when the server said so, it would talk over
the user for up to a second.

Stopping on the local voice detector alone is fast, but a cough, a keyboard clack or echo residue
would cut Jarvis off for nothing.

## Decision

Two stages:

1. **Duck:** when the local detector (after echo cancellation) sees the user start speaking while
   Jarvis is playing, drop playback volume sharply within one audio callback (~10–20 ms).
2. **Flush:** when the server sends `interrupted`, drop all queued audio and stop. If no
   `interrupted` arrives within a short window (tuned in M1), restore the volume and carry on.

## Consequences

- The user hears Jarvis yield almost immediately, and false alarms cost a brief dip, not a lost
  answer.
- The barge-in bench reports both numbers: onset → ducked, and onset → silent.
