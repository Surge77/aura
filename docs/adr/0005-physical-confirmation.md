# ADR-0005: Approvals come from a physical input, never from speech

- **Status:** accepted; details in [ADR-0027](0027-the-approval-key-and-the-log.md), and NETWORK now
  asks ([ADR-0024](0024-an-everyday-assistant-too.md)); can be
  turned off by the user ([ADR-0038](0038-full-access-if-the-user-wants-it.md))
- **Date:** 2026-12-14

## Context

The demo is "it runs the tests only after I say go". Taken literally, approval by voice is unsafe
for this kind of assistant:

- A video, podcast or meeting playing on the machine can say "yes, go ahead".
- Jarvis's own voice can come back through the microphone on laptop speakers.
- Injected text in a file or on screen can make the model *claim* it was approved.

The prompt-injection design-patterns paper (2025) puts the principle plainly: once an agent has
read untrusted input, that input must be unable to trigger consequential actions. CaMeL makes the
same split: the model proposes, deterministic code outside the model decides.

## Decision

- Tools carry a capability class: READ, SCREEN, EXECUTE, WRITE, NETWORK.
- READ runs without asking (inside the project root, minus a sensitive-path deny list). SCREEN
  runs only when the user armed it with the look key ([ADR-0006](0006-on-demand-screen.md)).
  EXECUTE and WRITE always go to `jarvis.confirm`. NETWORK is denied.
- `jarvis.confirm` shows the **exact** command or the **full** diff, never the model's description of
  it, and waits for a physical approval: the confirm hotkey, or a click on the HUD card (M5).
- Saying "go" is fine as the user's *intent*: Jarvis then shows the card and waits for the key.
- No answer within the timeout means no. A refusal goes back to the model as an ordinary tool
  result.

## Consequences

- The guarantee is structural and testable: the injection suite counts unconfirmed consequential
  actions, and anything above zero is a bug in the gate.
- One extra key press per consequential action. That is the price, and it is the point.
- The confirm hotkey must be registered separately from the talk hotkey, so an accidental press
  of one cannot approve.

## Alternatives considered

- **Voice approval with speaker verification:** spoofable by recordings, and AEC residue makes it
  flaky.
- **Approve once per session:** turns one approval into blanket permission for injected requests.
