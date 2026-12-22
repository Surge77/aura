# ADR-0020: One key opens, finishes, interrupts and closes a conversation

- **Status:** accepted
- **Date:** 2026-12-20

## Context

`RegisterHotKey` reports presses, not releases, so the key cannot be hold-to-talk
([IDEAS](../IDEAS.md)). One press has to mean the right thing at each moment, and the microphone
must not stay open because somebody forgot about it.

## Decision

| When the key is pressed | It |
|---|---|
| no conversation is open | opens the microphone and the speaker, and listens |
| the user is talking | ends the turn now, without waiting for the silence; over AURA, only once it took the speech for the user's, else it interrupts AURA ([ADR-0023](0023-interruptions-go-out-whole.md)) |
| AURA is speaking or working | silences it at once and listens |
| nothing is going on | closes the microphone |

- Within a conversation the user just talks: follow-up questions and interruptions need no key.
- With nobody speaking for **20 s**, AURA closes the microphone itself and says so.
- The audio devices are open only during a conversation, so Windows' microphone indicator tells
  the truth.
- Keys and microphone frames are handled by one task in one queue, so a press never lands in the
  middle of a half-processed frame.
- The default is **Ctrl+Alt+A**; `--key` changes it. If another program owns the combination,
  AURA says so instead of starting with a dead key.

## Consequences

- Opening the devices takes about 0.15 s after the press. AURA shows "listening" only once they
  are open.
- A device unplugged mid-conversation closes it with a notice. PortAudio lists devices once per
  process, so picking up a new one needs a restart.
- The confirm key of M3 is a separate combination (ADR-0005): this key can never approve anything.
