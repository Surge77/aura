# ADR-0018: What counts as a barge-in, and when a new turn starts

- **Status:** superseded by [ADR-0022](0022-jarvis-marks-the-users-turns.md): the server missed most spoken interruptions out loud
- **Date:** 2026-12-17
- **Refines:** [ADR-0015](0015-duck-locally-flush-on-server.md), [ADR-0016](0016-jarvis-owns-tool-call-lifecycle.md)

## Context

Writing the session orchestrator turned up three cases the two ADRs left open:

1. **The server's turn is over but playback is not.** The model sends audio faster than real
   time, so `turn_complete` arrives while seconds of speech are still queued locally. If the user
   talks over that tail, the server sees a *new* user turn and never sends `interrupted`.
   Under ADR-0015 alone, Jarvis would duck, wait for a confirmation that never comes, and then
   restore the volume, so it talks over the user.
2. **ADR-0016 says local voice onset abandons pending tool calls.** A cough during an answer
   would then cancel a running tool, which is the false alarm ADR-0015 exists to avoid.
3. **The talk key pressed while Jarvis is speaking** is an explicit interruption, but the model's
   turn keeps streaming until the server notices the new speech.

## Decision

- **A ducked barge-in is confirmed by either** the server's `interrupted` **or** a transcript of
  the user's words (`input_transcription`) arriving while ducked. Either one flushes playback,
  abandons pending tool calls and hands the floor to the user. With no confirmation within
  `duck_hold_s` (1.5 s, longer than the slowest `interrupted` in spike C, 1,181 ms) the volume
  comes back.
- **Onset abandons tool calls only when nothing is playing.** If Jarvis is silent (for example,
  waiting on a tool), the user speaking *is* the next turn. If Jarvis is playing, onset only ducks,
  and abandonment waits for the confirmation above.
- **The talk key while playing flushes at once**, and if the model is still generating, the rest
  of that turn's audio is dropped until its `turn_complete` or `interrupted`.

## Consequences

- A cough costs a 1.5 s dip in volume, never a lost answer or a cancelled tool.
- A real interruption of the queued tail is confirmed by the transcript, typically within a few
  hundred milliseconds of the user's first word. The barge-in bench (M1 part 3) reports
  onset → ducked and onset → silent for both confirmation paths.
- If echo cancellation leaks Jarvis's own voice and the server transcribes it as user speech, Jarvis
  will cut itself off. That is the same failure as the server self-interrupting, so the M1
  speaker test (ADR-0004) already covers it.
