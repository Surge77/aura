# 2026-12-14 — M0: foundation and spikes

## Done

- Repository, research, plan, architecture, threat model, ADRs 0001–0012.
- Package skeleton on Python 3.12 (numpy 2.5 has dropped 3.11, so ADR-0003 was corrected the
  same day), uv lock, pyright strict, CI on Windows.
- Spikes A, B (synthetic) and C against the real `gemini-4-live` API on the free tier.

## Measured

All numbers come from `spikes/results/`. Small samples (n = 2–3): enough to make decisions, not
enough to publish.

### Spike A: spoken round trip

| | run 1 | run 2 | run 3 |
|---|---|---|---|
| connect | 9,549 ms | 3,480 ms | 2,025 ms |
| text in → first audio | 790 ms | 728 ms | 789 ms |
| end of speech → first audio, **server decides end of speech** | 1,464 ms | 1,175 ms | 1,169 ms |
| end of speech → first audio, **client sends `audio_stream_end`** | 778 ms | 795 ms | 765 ms |

Connect times in the `audio_stream_end` runs: 1,652 / 1,334 / 1,463 ms. The model heard the
question correctly in all six runs. In one `audio_stream_end` run it repeated the question
instead of answering it, probably carrying over turn 1's "say exactly this" instruction; worth
watching, not a design input.

Token rates from `usage_metadata`: about **25–28 audio tokens per second** of model speech, and
each turn's prompt count includes the whole history (turn 2 billed 185–193 prompt tokens).

### Spike C: tool calls and barge-in

| | run 2 | run 3 |
|---|---|---|
| text request → `tool_call` | 1,093 ms | 319 ms |
| tool response sent → first audio | 604 ms | 664 ms |
| user speech onset → server `interrupted` | 1,181 ms | 574 ms |
| `tool_call_cancellation` messages | 0 | 0 |

An earlier run (result file overwritten by the final script) gave 413 ms, 612 ms and 554 ms.
`spikes/common.py` now names every result file by mode and timestamp, so this cannot happen again;
the review fix run is `c_tool_roundtrip.default.20261214T113618.json`, and spike C now waits for
the recording turn to finish before reusing it.

- The model does **not** speak while a NON_BLOCKING call is pending: it ends its turn right after
  the call and speaks once the result arrives.
- A call left pending after the model's turn has ended is **never cancelled by the server**, even
  when the user talks over it and says "never mind".
- Interrupting mid-sentence works: `interrupted` arrives, the turn completes, the model answers
  the interruption.

### Spike B: echo cancellation (synthetic only)

WebRTC's audio processing module through `livekit.rtc` 1.3.0 loads and runs on Windows. With a
simulated echo (the model's own ~11 s of counting, delayed 60 ms, smeared, halved, plus noise),
three runs: **21.5 / 22.9 / 22.4 dB** echo reduction. Each transcription ends with a spoken
sentinel question, so an empty answer can be told apart from a turn that never completed. The raw
microphone transcribes as all twelve numbers; the processed signal, in a **completed**
transcription, contains **no** number words, only the sentinel.

**Correction (from the PR #1 review).** The first version of this spike reported "the processed
signal transcribes as nothing", but it sent audio at 4x real time with no sentinel, and the server
does not complete a turn for audio paced like that: even a clean question alone went unanswered.
That result was inconclusive, not a pass, and its file was removed. Two more runs from
intermediate script versions were discarded for the same reason. The three runs above use
real-time pacing (the two earlier ones record the transcript before the sentinel instead of an
`echo_words` list; same transcription path).

Side finding for M1: **audio must be sent at real-time pace.** Faster-than-real-time audio was
heard (transcribed) only when it was mixed with longer speech, and a short utterance alone never
produced a turn.

**Not yet done:** the live test. Headphones were plugged in, so the only microphone was the
headset's. The live mode (`spikes/b_echo_cancel.py live --out 5 --in <laptop mic>`) needs the
headset unplugged and plays about 12 s of counting through the laptop speakers.

## Decisions this changed

- [ADR-0013](../adr/0013-client-ends-the-turn.md): the client decides end of speech and sends
  `audio_stream_end`. Worth 400–700 ms per turn.
- [ADR-0014](../adr/0014-connect-ahead-of-the-user.md): connect before the user speaks; connecting
  took 1.3–9.5 s.
- [ADR-0015](../adr/0015-duck-locally-flush-on-server.md): duck playback on local voice onset,
  flush on the server's `interrupted`; the server took 554–1,181 ms to notice.
- [ADR-0016](../adr/0016-jarvis-owns-tool-call-lifecycle.md): Jarvis cancels and discards stale tool
  runs itself.
- [ADR-0017](../adr/0017-compression-sized-for-free-tier.md): trigger context compression far
  below the default, sized to the free tier's 65k tokens per minute.

## Next

1. Live echo test with the headset unplugged (finishes spike B, settles ADR-0004).
2. Merge PR #1, then start M1 on `feature/m1-voice-loop`: the `VoiceBackend` protocol and the
   scripted fake backend first, so everything after it is testable offline.
