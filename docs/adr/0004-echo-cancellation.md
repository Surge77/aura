# ADR-0004: Cancel echo on the client, fall back to half-duplex

- **Status:** accepted; synthetic check passed (21.5–22.9 dB, no echoed words heard; spike B), live speaker test pending
- **Date:** 2026-12-14

## Context

The user works on both headphones and laptop speakers. On speakers, the microphone picks up
Jarvis's own voice. Gemini Live has no server-side echo cancellation, so its voice detection hears
Jarvis speaking, treats it as the user, and the model interrupts itself.

WebRTC's Audio Processing Module (APM) solves this in browsers and calls. LiveKit's Python SDK
exposes it (`livekit.rtc`): echo cancellation, noise suppression and gain control on exact 10 ms
frames, with the speaker signal fed in as a reverse stream.

## Decision

1. **Primary:** run every microphone frame through the WebRTC APM with echo cancellation on, and
   feed every played frame to it as the reverse stream.
2. **Fallback:** half-duplex. While Jarvis speaks, microphone audio is not sent; the user interrupts
   with the hotkey instead of their voice.
3. Jarvis picks per output device: headphones need neither; speakers use the APM if spike B passed,
   otherwise half-duplex. The choice is logged in the trace so latency numbers say which mode
   produced them.

Two tests decide whether (1) is viable on this Windows machine:

- **Spike B (M0), offline.** Play about 12 s of Jarvis's voice through the laptop speakers while
  recording the laptop microphone, run the recording through the APM, and transcribe raw and
  processed audio with Gemini Live. **Pass:** the processed transcription completes with no words
  of the played speech while the raw one contains them, and echo reduction is at least 15 dB.
  A transcription that times out is inconclusive, not a pass.
- **M1 acceptance, live.** In a real session on speakers, ask Jarvis for a 60-second answer and
  count `interrupted` events with no human speaking, with the APM on and off. **Pass:** zero with
  the APM on. This is the number the ADR is really about; spike B only says whether it is worth
  building.

## Consequences

- One more native dependency (`livekit`) if the spike passes; audited before adding.
- Barge-in numbers are reported separately for headphones and speakers, because they are
  different systems.
- Half-duplex is worse UX but always works, so the project never blocks on audio quirks.

## Alternatives considered

- **Headphones only:** simplest, but excludes how the user actually works.
- **Microsoft Speech SDK AEC:** Windows-only and pulls in a large SDK for one feature.
- **Software echo gate (energy threshold during playback):** cheap, but cuts off real barge-ins.
