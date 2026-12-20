# ADR-0019: Send only speech, and end turns early

- **Status:** accepted
- **Date:** 2026-12-20
- **Refines:** [ADR-0013](0013-client-ends-the-turn.md)

## Context

With the microphone open for a whole conversation, streaming everything it hears would send the
room to Google (on the free tier, as training data), spend about 25 tokens a second on silence,
and make the connection look busy for ever, so it could never be recycled.

ADR-0013 also left open how long a silence ends a turn. Too long is felt on every answer; too
short cuts people off mid-thought.

## Decision

- Nothing is sent until the local detector hears speech (three 32 ms windows in a row). Then the
  **0.3 s before it** goes first, so the first consonant is not lost, followed by the speech and
  the silence that ends it.
- A turn ends after **0.4 s** of silence. If the user was only pausing and goes on, that is a new
  onset: an answer that arrives while they are talking starts ducked (ADR-0015) and is flushed as
  soon as the server notices. So ending too early costs a moment of quiet speech, not a lost
  sentence, and the threshold can be short.

## Consequences

- Background noise, typing and silence stay on the machine. Other people talking do not: the
  detector finds speech, not the user. The talk key is the control for that (ADR-0020).
- 0.4 s is a starting value. The latency bench reports it together with the number of turns cut
  short, and may change it.

## Alternatives considered

- **Stream continuously and let the server decide:** simplest, but see the context above, and
  400–700 ms slower per turn (spike A).
- **A longer silence, around 0.8 s:** fewer false ends, paid for on every single answer.
