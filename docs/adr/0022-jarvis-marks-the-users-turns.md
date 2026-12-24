# ADR-0022: Jarvis marks the user's turns, and confirms barge-ins itself

- **Status:** accepted; how a confirmed barge-in is sent is superseded by
  [ADR-0023](0023-interruptions-go-out-whole.md)
- **Date:** 2026-12-22
- **Supersedes:** the server-side parts of [ADR-0013](0013-client-ends-the-turn.md),
  [ADR-0015](0015-duck-locally-flush-on-server.md) and [ADR-0018](0018-what-counts-as-a-barge-in.md)

## Context

The first latency bench run out loud (`bench/latency.py --real`: the laptop speaker plays the
questions and Jarvis's voice into the real microphone array, 2026-12-21) found what the simulated
room could not:

1. **The server missed 7 of 10 spoken interruptions.** It sent neither `interrupted` nor a
   transcript, and once its own turn ended it dropped the speech: the question was never
   answered. ADR-0018's confirmations never came, so Jarvis finished its sentence over the user.
   The user's voice was not the problem: the echo canceller kept it within 2-5 dB.
2. **Echo residue starts false turns.** 8 times in 50 answers, a trace of Jarvis's own voice that
   the canceller left (at -10 to -23 dB of what the microphone heard) was speech-like enough for
   the voice detector. Each one ducked Jarvis and sent the server a stray `audio_stream_end`.

Spike F (`spikes/f_manual_activity.py`) turned the server's activity detection off and marked
the user's turns with `activity_start` / `activity_end`. 6 of 6 interruptions were transcribed
word for word and answered, whether the server was still generating (`interrupted` came 477-656
ms after `activity_start`) or had finished its turn and the client was still playing it.

## Decision

- **The client marks every user turn.** Server-side activity detection is disabled. The first
  audio chunk of a turn is preceded by `activity_start`, and the local detector's end of speech
  sends `activity_end` (instead of `audio_stream_end`). `activity_start` cuts off any answer in
  progress (`START_OF_ACTIVITY_INTERRUPTS`).
- **While Jarvis has the floor (speaking, or an answer owed), speech is held until the detector
  confirms it is the user's**, and nothing reaches the server before that: a sound in the room
  must not cut off an answer being prepared either. The onset still ducks playback at once (ADR-0015, stage one).
  Confirmation (`BargeInRule`), measured from the start of speech:
  - after **0.25 s**, if at least **-8 dB** of the microphone's energy survived echo cancellation
    (users kept -1 to -6 dB; echo residue -10 to -23 dB), so a short "stop" works; or
  - after **0.6 s** of speech whatever the canceller did (the longest stray was under 0.5 s).
- **A confirmed barge-in hands over the floor at once**: playback is flushed, pending tool calls
  are abandoned (ADR-0018), the held speech and the pre-roll are sent, and the rest of the answer
  still streaming in is dropped until the server's `interrupted` or `turn_complete`, as after the
  talk key. (The first out-loud run of this design played it at full volume for 0.5-1.1 s, over
  the user: the server transcribed 1 interruption of 10 in full.)
- **An onset that ends unconfirmed is dismissed**: the volume comes back and nothing is sent. The
  1.5 s duck hold stays only as a backstop.
- The server's `interrupted` still flushes (for example after the talk key), but no longer
  decides anything; transcripts no longer confirm barge-ins.

## Consequences

- Barge-in no longer depends on the server hearing the user over its own voice, and stray
  onsets cost a short dip in volume and nothing else: no stray turns reach the model.
- Stopping Jarvis takes the confirmation time after the onset (about 0.16 s for a clear word, 0.5 s
  otherwise) instead of the server's 0.5-1.2 s, when the server noticed at all.
- The rule is tuned on one laptop (Intel Smart Sound array, Realtek speakers at full volume). The
  out-loud bench reports confirmations and dismissals (`barge_ins_dismissed`) so other rooms can
  be checked; `BargeInRule` is the single place to retune.
- With the server's detection off, a turn only ends when Jarvis says so: the local detector and the
  talk key are now the only ways to end one.
