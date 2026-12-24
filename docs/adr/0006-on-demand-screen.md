# ADR-0006: Send the screen only when asked, one frame at a time

- **Status:** accepted; the tool and its class replaced by [ADR-0029](0029-the-look-key.md)
- **Date:** 2026-12-14

## Context

The Live API accepts video as individual JPEG/PNG frames, at most one per second. Streaming the
screen continuously would make "what's this?" instant, but:

- Jarvis runs on the Gemini **free tier**, where Google may use submitted content to improve its
  products. A continuous stream would send everything on screen: code, chats, secrets.
- Sessions with video are capped at **2 minutes** without context-window compression (15 minutes
  for audio only), and every frame costs tokens against a 65k tokens-per-minute free quota.
- Most questions do not need pixels: the foreground window's title already says which file is open.

## Decision

- No screen streaming, ever, in v1.
- Grounding goes cheapest first: (1) foreground window title, process and VS Code file parsed from
  the title, (2) a single screenshot through the `look_at_screen` tool.
- **The user authorises a screenshot, not the model.** `look_at_screen` has its own capability
  class, SCREEN. The gate allows it only if the current turn was *armed*: started with the
  separate look hotkey, or with the HUD's eye toggle on (M5). Arming covers one capture in one
  turn. Whether a question is "about the screen" is never judged by the model; an unarmed request
  is refused, and the refusal tells the model to ask the user to press the look key.
- Screenshots are of the active window's monitor, downscaled, JPEG, captured with snipline's
  mixed-DPI-correct code.
- Every screenshot taken is written to the audit log (time, monitor, size), not the pixels.

## Consequences

- The README can say exactly when the screen leaves the machine.
- "Look at this" has one extra round trip (the tool call) compared with streaming.
- Some deictic questions will fail without pixels; the deictic test set measures how many.

## Alternatives considered

- **Stream at 1 fps:** best grounding; worst privacy, cost and session length.
- **Local vision model:** keeps pixels local, but a 4B model took ~12 s per screenshot on this
  machine's GPU (GTX 1650) in an earlier project, far outside the latency budget.
