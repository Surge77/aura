# ADR-0047: "Jarvis" is enough

- **Status:** accepted; extends [ADR-0037](0037-openwakewords-ready-model.md)
- **Date:** 2026-12-26

## Context

The user wants to say just "Jarvis". openWakeWord's model was trained on "hey jarvis", and heard the name alone in
22 of 42 calls on a headset. A lower threshold hardly helped (24 at 0.3).

## Decision

**Three networks listen for the name, and the surest one counts.** To openWakeWord's come `jarvis_v1` and `djar_vis`
from the [Home Assistant community's collection](https://github.com/fwartner/home-assistant-wakewords-collection)
(MIT, 0.2 MB each). They use the same first two networks, so the two cost next to nothing.

**"Hey Jarvis" still works,** and is heard more often than before.

**`jarvis wake` fetches them** from one fixed state of the collection, checked by SHA-256, like the others.

**The user's voice has to reach 0.20 for the name,** not 0.25: it is only half a second long. The question after it is
checked as before ([ADR-0045](0045-only-the-users-voice.md)).

## Consequences

- At the usual threshold of 0.5 (`bench/wake.py`, seven of Windows' voices, 42 calls each,
  `wake.20261226T121645.json`):

  | | Headset | Laptop across the desk | With people talking |
  |---|---|---|---|
  | "Jarvis" | 40 | 33 | 24 |
  | "Hey Jarvis" | 41 | 39 | 28 |
  | "Hey Jarvis", before | 40 | 35 | 27 |

- **Accents still matter.** Across the desk the American voices were heard 18 of 18 times, the Indian English ones
  9 of 12 and the Hindi ones 6 of 12.
- **A shorter word is easier to mistake.** Two false alarms in 1.27 hours of documents read by synthetic voices,
  where there were none, and one in two hours of 74 real people reading (a trial, no run file). Once Jarvis knows the
  user's voice, most of those of other people stop there.
- **Talking about Jarvis calls it.** "Jarvis is slow today" starts a conversation. After 8 quiet seconds it closes.
- With 74 people and half a second of speech, the user passes 0.20 in 98 % of tries and others in 16 %; at 0.25 it
  was 95 % and 8 % (a trial, no run file).
- With the real model in the simulated laptop room, four voices, 12 calls: all woke it, and the 8 questions were
  answered. The name alone got "Yes?" twice and "I didn't catch that" twice.
- How `djar_vis` was trained is not documented. It is there because it hears what the other two miss.

## Alternatives considered

- **`jarvis_v1` alone:** 37, 29 and 21 of 42.
- **`jarvis_v2`,** its stricter version: 19, 20 and 11 of 42.
- **Training our own:** still the way for whoever wants to sell Jarvis, or hear one accent better.
