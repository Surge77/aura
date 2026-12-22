# 2026-12-22: people in the room

An out-loud run with people talking nearby: AURA took them for the user 38 times. Looking into it
showed something worse. AURA stopped for the user, but the server had understood only 4 of 25
interruptions. Reasons, options and decision: [ADR-0023](../adr/0023-interruptions-go-out-whole.md).

Correction to the earlier notes: the voices in that run were not all distant. Many were as clear
and as loud as the test questions, and the server transcribed one of them.

## Measured (simulated laptop room, synthetic voices)

| Interruptions understood | before | after |
|---|---|---|
| Nobody else talking | 4 of 10 | 9 of 9 |
| People talking without a break, 12 dB quieter | 2 of 10 | 10 of 10 |

- In the quiet run AURA interrupted itself twice within its first seconds of speech (echo the
  canceller had not learned yet) and then went on. The rule that lets it through is ADR-0022's.
- With people 6 dB quieter AURA hardly finishes an answer. Voice recognition is the way out.

## Not verified

- A full latency run with this code. Both were stopped after 21 questions because the machine ran out
  of memory. The README's latency numbers are from the code before ADR-0022.
- A real person interrupting, in a real room.
