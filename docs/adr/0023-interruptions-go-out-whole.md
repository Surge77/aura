# ADR-0023: What is said over Jarvis goes out whole, and the model judges who it was for

- **Status:** accepted
- **Date:** 2026-12-22
- **Supersedes:** in [ADR-0022](0022-jarvis-marks-the-users-turns.md), how a confirmed barge-in reaches
  the server. Changes the talk key of [ADR-0020](0020-what-the-talk-key-does.md) in one case.

## Context

The last out-loud run happened while people were talking in the room. Jarvis took them for the user
38 times. Looking into it turned up a second, larger problem.

1. **Jarvis stopped, but had not understood.** Of the 25 interruptions in the out-loud runs, the
   server transcribed 4. ADR-0022 cut Jarvis's voice off locally, while the server often never
   noticed the user, finished its old answer unheard, and dropped the question.
2. **Why:** while it is answering, `gemini-4-live` stops only for live audio it can make words of.
   The echo canceller removes most of the first 0.3 s of an interruption, and one that starts
   garbled was ignored in 2 of 6 silent trials. The same clips sent while it was idle were
   understood in 7 of 8 cases.
3. **It also ignores speech between a turn's end and the first sound of its answer** (3 of 3).
4. **The people in the room were often as loud as the user.** Loudness alone cannot separate them.

Ruled out ([spike H](../../spikes/h_second_opinion.py) and probes): `NO_INTERRUPTION` (everything
said over the answer is lost); a second, listen-only connection (it spends the same quota and
sometimes answers); a one-off transcription request (1.3-33 s, and it invents words); proactive
audio (side talk still answered in 2 of 4).

## Decision

- **Speech over Jarvis is held until it is over, then sent as one complete turn**
  (`VoiceBackend.send_turn`: the recording in `send_client_content`, `turn_complete`). That always
  stops the answer under way. Jarvis still goes quiet as soon as the barge-in is confirmed. The
  recording starts a second before the onset, because the canceller makes the detector late. At
  most the latest 30 s are kept.
- **A turn that is ready while an answer is about to start waits for its first sound**, 1.5 s at
  most.
- **A note goes with it** (`note_for`): how much of the old answer the user had heard, and to
  answer if it was a question, or go on from there if it was people talking to each other.
  The wording matters: in [spike I](../../spikes/i_whole_turns.py) a softer one got 2 of 8 questions
  answered, this one 7 of 8. With no note it was 8 of 8, and other people were ignored 8 of 8
  times; but in an earlier probe without one, 4 of 8 asides were answered or ended the answer. The
  note is kept because only it tells the server what was never heard. The system prompt says the
  same about the room in general.
- **Two loudness checks** (`Loudness`), tuned on the recorded runs:
  - within an utterance, speech 15 dB below its loudest moment counts as silence, so a voice
    across the room cannot keep the user's turn open;
  - over Jarvis, speech 10 dB below the user's usual level does not interrupt. The usual level is
    the median of the last 5 turns the server made words of. Until there is one, anybody may.
- **The talk key interrupts Jarvis even while somebody is talking**, unless Jarvis has already taken
  that speech for the user's; then it ends their turn, as before.
- **At the quota limit Jarvis still stops, but the words are not sent.** Each interruption bills the
  whole prompt again, about 3k tokens.

## Measured

`bench/interruptions.py`: Jarvis is interrupted with another question a second into its answer, in a
simulated room with the laptop's measured echo, reverberation and noise. Understood means the new
question was answered.

| Understood | before | after |
|---|---|---|
| Nobody else talking | 4 of 10 | 9 of 9 |
| People talking without a break, 12 dB quieter than the user | 2 of 10 | 10 of 10 |

Out loud on the laptop's speakers, with nobody else talking: 7 of 7, against 4 of 25 before.

The other runs with people 11-12 dB quieter, while this was being tuned, understood 31 of 34. From
the user's last word to the new answer: p50 1.1-1.2 s.

Replaying the four out-loud runs through the loudness checks: every question is still heard, 35 of
36 interruptions by the user pass at once, and 10 of the other 44 are blocked. With people in the
room, the turn end that took longest (p95) came down from 2.2 s to 1.3 s after the last word.

## Consequences

- The server's view of the conversation is corrected after every interruption, so an answer cut off
  by somebody else is picked up again instead of lost.
- An interruption is answered only after the user stops talking and the turn is uploaded. It was
  the same before; only the upload is new, and it did not show in the numbers.
- The server sends no transcript of a whole turn, so what the user said over Jarvis is not captioned,
  and does not teach how loud they are.
- **Not solved: people as loud as the user.** With a conversation 6 dB quieter and no pauses, Jarvis
  is interrupted at nearly every sentence, never finishes an answer, and reaches the quota limit.
  Only recognising the user's voice would settle that. It needs a speaker model, a new dependency
  with its own review and ADR. Until then: a headset, or the talk key.
