# 2026-12-22: people in the room

An out-loud run with people talking nearby: Jarvis took them for the user 38 times. Looking into it
showed something worse. Jarvis stopped for the user, but the server had understood only 4 of 25
interruptions. Reasons, options and decision: [ADR-0023](../adr/0023-interruptions-go-out-whole.md).

Correction to the earlier notes: the voices in that run were not all distant. Many were as clear
and as loud as the test questions, and the server transcribed one of them.

## Measured (simulated laptop room, synthetic voices)

| Interruptions understood | before | after |
|---|---|---|
| Nobody else talking | 4 of 10 | 9 of 9 |
| People talking without a break, 12 dB quieter | 2 of 10 | 10 of 10 |

- In the quiet run Jarvis interrupted itself twice within its first seconds of speech (echo the
  canceller had not learned yet) and then went on. The rule that lets it through is ADR-0022's.
- With people 6 dB quieter Jarvis hardly finishes an answer. Voice recognition is the way out.

## Out loud (laptop speakers at 50%, synthetic voice)

- **7 of 7 interruptions understood**, against 4 of 25 before. New answer 1.4 s (p50) after the last
  word. Jarvis never stopped for anything else.
- 3 of 10 opening questions got no transcript and no answer, so there was nothing to interrupt. They
  were ordinary turns, not interruptions, and quiet ones (194-370 RMS at the microphone). Earlier
  runs lost 13 and 15 of 60 the same way. The new prompt is not the cause: with old and new, equally
  quiet questions were answered equally often (8, 3 and 0 of 8 at three levels). Jarvis says nothing
  when this happens, which is worth fixing.

## After the review fixes

- Five more interruptions in the simulated quiet laptop room: 5 of 5 stopped Jarvis, 4 of 5 understood
  (the fifth was taken for somebody else, and Jarvis went on with its old answer). Together with the
  runs above: 13 of 14 in that room.
- The note now quotes only what was played. The server runs about a second ahead of the speaker, so
  it used to claim the user had heard more. On clean clips both rules did equally well: 6 of 6
  questions answered, 3 of 4 asides ignored.

## Not verified

- A full latency run with this code. Both were stopped after 21 questions because the machine ran out
  of memory. The README's latency numbers are from the code before ADR-0022.
- A real person interrupting, in a real room.
