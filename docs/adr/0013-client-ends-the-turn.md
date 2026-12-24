# ADR-0013: The client decides when the user has finished speaking

- **Status:** accepted; the signal is now `activity_end`, and server-side detection is off ([ADR-0022](0022-jarvis-marks-the-users-turns.md))
- **Date:** 2026-12-14

## Context

Spike A measured end of speech → first reply audio with the same spoken question, three runs each:

- Server-side voice detection decides the turn is over: **1,169–1,464 ms**.
- The client sends `audio_stream_end` as soon as speech stops: **765–795 ms**.

The difference is mostly the server waiting for enough silence before it believes the user is
done.

**What these numbers are, exactly:** the timer starts when the last chunk of a *generated* clip
has been sent, not when a local detector finds the last voiced frame, and each run generated a
new clip. So they are clip-end measurements: they show the size of the server's silence wait,
not the latency of the detector proposed below. M1's latency bench measures the real path
(detector decision → `audio_stream_end` → first audio played) over fixed recorded utterances.

## Decision

- A local voice activity detector (Silero, on ONNX Runtime) runs on the microphone stream after
  echo cancellation.
- When it sees end of speech (a short silence, tuned in M1), Jarvis sends `audio_stream_end=True`.
- Server-side detection stays on as a backstop, and keeps barge-in working.
- The same local detector timestamps "last voiced frame", the start of the headline latency span
  (see [ARCHITECTURE](../ARCHITECTURE.md#latency-spans)).

## Consequences

- About 400–700 ms saved per turn, which is most of the gap between ~1.3 s and the sub-second goal.
- A too-eager silence threshold cuts users off mid-thought. The threshold is a measured trade-off
  in M1, not a guess: the latency bench and a "cut-off" count are reported together.
