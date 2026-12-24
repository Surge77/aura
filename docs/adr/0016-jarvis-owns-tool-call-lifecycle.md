# ADR-0016: Jarvis owns the lifecycle of tool calls

- **Status:** accepted; a new turn no longer withdraws an open approval
  ([ADR-0027](0027-the-approval-key-and-the-log.md))
- **Date:** 2026-12-14

## Context

Google's docs say pending tool calls are cancelled with `toolCallCancellation` when the user
interrupts. Spike C found a gap: with `NON_BLOCKING` functions the model ends its turn right after
requesting the call, and once the turn has ended, **no cancellation is ever sent**, even when the
user says "never mind" over it (0 cancellations in every run).

Left alone, a slow tool (a test run) would finish later and its result would make the model start
talking about something the user already abandoned. Worse, an EXECUTE tool waiting for
confirmation would still be waiting.

## Decision

- Every tool run is an asyncio task tracked by call ID in the session.
- When the user starts a new turn (local voice onset or the talk hotkey) while calls are pending,
  Jarvis cancels the pending READ runs and **invalidates any open approval in the gate**, not just
  its HUD card. Approvals are bound to a request ID; once invalidated, a confirm press arriving
  later approves nothing and is logged as a rejected late press. This matters most in headless
  mode, where there is no card to see disappear.
- If a result arrives for a call Jarvis has abandoned, it is sent with scheduling `SILENT` (so the
  model knows the call ended without speaking about it), or dropped if the session has moved on.
- `toolCallCancellation` from the server, when it does arrive, goes through the same path.

## Consequences

- Jarvis never speaks about stale work, and a confirmation card never outlives the request it
  belongs to.
- Cancelling an EXECUTE run that has already started (tests running) means stopping a process;
  M4's test runner must support that cleanly.
