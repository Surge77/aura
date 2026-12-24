# ADR-0024: Jarvis is an everyday assistant as well as a developer's

- **Status:** accepted
- **Date:** 2026-12-22
- **Changes:** the scope and milestone order in [PLAN.md](../PLAN.md); how a NETWORK action is
  decided in [ADR-0005](0005-physical-confirmation.md)

## Context

The plan was for a developer's assistant only, because big labs already ship general ones. After
the first real conversations with Jarvis its user wants both: help with code, and everyday things on
the same PC. Most questions so far were not about the project, and Jarvis could only say what it
cannot do.

## Decision

- **One assistant, both roles.** No modes to switch between: the tools and the notes decide what it
  can help with.
- **A new milestone M2, everyday assistant**, comes before the screen: memory, saying so when it did
  not catch something, the approval key with its log, then control of the PC.
- **The approval key and the audit log move up from M3 to M2**, ahead of the first tool that needs
  them. The injection suite moves to M4 and covers the PC tools too.
- **What PC control may do:**

| At once | Only after the approval key | Not in this milestone |
|---|---|---|
| open an installed app, by name, without arguments | open a web link | delete files |
| volume, play and pause | close an app | send messages or mail |
| time, battery, timers | create a note or a file | passwords, payments |
| switch between project folders the user has allowed | | |

- **A link needs the key** because its address can carry data out: a file could talk the model into
  opening `https://example.com/?q=<what it just read>`.

## Consequences

- The end point in PLAN.md grows by one milestone. The measured claims stay the same: latency,
  grounding, safety.
- Gemini's built-in web search refused every request on the free tier's key (4 of 4 with a quota
  error, while requests without it went through). Search waits for a paid tier or another service;
  see [IDEAS.md](../IDEAS.md).
- More tools mean a longer prompt, billed with every turn (ADR-0017). Each one has to earn it.
