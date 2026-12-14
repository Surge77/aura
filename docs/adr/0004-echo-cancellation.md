# ADR-0004: Cancel echo on the client, fall back to half-duplex

- **Status:** accepted; synthetic check passed (22.3 dB, spike B), live speaker test pending
- **Date:** 2026-12-14

## Context

The user works on both headphones and laptop speakers. On speakers, the microphone picks up
AURA's own voice. Gemini Live has no server-side echo cancellation, so its voice detection hears
AURA speaking, treats it as the user, and the model interrupts itself.

WebRTC's Audio Processing Module (APM) solves this in browsers and calls. LiveKit's Python SDK
exposes it (`livekit.rtc`): echo cancellation, noise suppression and gain control on exact 10 ms
frames, with the speaker signal fed in as a reverse stream.

## Decision

1. **Primary:** run every microphone frame through the WebRTC APM with echo cancellation on, and
   feed every played frame to it as the reverse stream.
2. **Fallback:** half-duplex. While AURA speaks, microphone audio is not sent; the user interrupts
   with the hotkey instead of their voice.
3. AURA picks per output device: headphones need neither; speakers use the APM if spike B passed,
   otherwise half-duplex. The choice is logged in the trace so latency numbers say which mode
   produced them.

Spike B decides whether (1) is viable on this Windows machine: play AURA's voice through the
speakers for a minute and count self-interruptions with and without the APM.

## Consequences

- One more native dependency (`livekit`) if the spike passes; audited before adding.
- Barge-in numbers are reported separately for headphones and speakers, because they are
  different systems.
- Half-duplex is worse UX but always works, so the project never blocks on audio quirks.

## Alternatives considered

- **Headphones only:** simplest, but excludes how the user actually works.
- **Microsoft Speech SDK AEC:** Windows-only and pulls in a large SDK for one feature.
- **Software echo gate (energy threshold during playback):** cheap, but cuts off real barge-ins.
