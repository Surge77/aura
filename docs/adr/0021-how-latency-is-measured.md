# ADR-0021: Measure latency from the true end of speech, with a trace that holds no words

- **Status:** accepted
- **Date:** 2026-12-21
- **Refines:** [ADR-0013](0013-client-ends-the-turn.md), [ADR-0019](0019-only-speech-leaves-the-machine.md)

## Context

The README promises end-of-speech to first-audio latency, p50 and p95, over 50 recorded
utterances, and the barge-in stop time. Several clocks could start "end of speech": the last voiced
sample, the detector's decision (0.4 s later, ADR-0019), or `audio_stream_end` reaching the server.
Starting from the detector would hide the 0.4 s the user actually waits through.

Traces are also useful outside the bench (a slow turn in real use, a bug report), so writing one
must not leak what was said or read.

## Decision

- **The headline number runs from the last voiced sample of the user's speech to the first block
  of Jarvis's voice handed to the speaker.** The bench knows the last sample because it plays the
  recording; a live run does not, so there the end is estimated as the detector's decision minus
  its 0.4 s of silence, and `jarvis latency` says so.
- The first sound is taken at the speaker's render callback, not at the network. The device's own
  output latency (about 25 ms on WASAPI, measured on 2026-12-20) comes on top and is not included.
- Barge-in stop time runs from the user's onset over Jarvis's speech to the moment Jarvis leaves the
  speaking state, which is when its playback is flushed.
- Percentiles are nearest rank, so every reported number was measured.
- The trace is written by wrappers around the existing seams (backend, observer, detector, render
  callback), so the session itself is unchanged. It holds times, states, tool names and Jarvis's own
  notices: never transcripts, tool arguments or tool results.
- The bench speaks with Windows' built-in voices, so anyone can rebuild the same 50 recordings.
  Simulated rooms (headphones, speakers) take the devices out of the number; a real voice in a
  real room is measured with `jarvis talk --trace`.

## Consequences

- The bench numbers include the 0.4 s end silence and every network hop: they are what a user
  waits for, less the device's output latency.
- Synthetic voices are clearer than people. The bench says nothing about how often the detector
  cuts a real speaker off; real traces will.
- A trace is safe to attach to an issue.

## Alternatives considered

- **Time from `audio_stream_end`:** the number the server is responsible for, 0.4 s smaller and
  misleading as a product claim. It is still in the trace (`end_turn`).
- **Recordings of a real voice in the repository:** a better test, but a voice is personal data,
  and nobody else could add to or rebuild the set.
- **Instrumenting the orchestrator directly:** it is already at the 300-line limit, and the seams
  give the same events.
