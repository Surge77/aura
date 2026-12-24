# 2026-12-24 · M5: "Hey Jarvis"

A conversation can now start without the key
([ADR-0037](../adr/0037-openwakewords-ready-model.md)). The project also got its name today
([ADR-0036](../adr/0036-the-name-is-jarvis.md)), and that made this easy: a trained model for these
words exists.

## What it showed

`bench/wake.py`, `wake.20261224T114610.json`. Seven of Windows' voices say "Hey Jarvis" and "Hey
Jarvis, what time is it?", slowly, normally and fast, in the simulated rooms:

| Voices | Headset | Laptop | Laptop, people talking |
|---|---|---|---|
| American (3) | 18 of 18 | 18 of 18 | 17 of 18 |
| Indian English (2) | 11 of 12 | 11 of 12 | 8 of 12 |
| Hindi voices speaking English (2) | 11 of 12 | 6 of 12 | 2 of 12 |

- **Accents matter,** as soon as the room is not quiet. The model was trained on
  synthetic voices made from mostly American and British speakers.
- **False alarms:** none in 1.46 hours of our own documents read aloud. Of 105 sentences made to sound
  like it, 12 woke it: "Hey Charles" with 5 of 7 voices, "Hey Travis" with 2, and "Jarvis is the name
  of the assistant" with 3.
- **Cost:** 0.3 % of a core in a quiet room, 12 % while somebody talks.

With the real model and a simulated laptop, "Hey Jarvis, what time is it?" was answered without a key,
and "Alexa, what is the weather?" was not. On the real microphone, adding the speaker takes 0.2 s and
leaves no gap in what is heard.

## What went wrong on the way

- The bench first heard only 24 of 42 calls on the headset: it sent the voice through a filter meant
  for Jarvis's own echo.
- Then it counted 4 false alarms. All were a document that says "hey jarvis", which the bench was
  meant to leave out. The detector was right each time.
- `jarvis wake` gave up when the connection stalled, on the first real try. It now goes on where it
  stopped.
- Said alone, the name got a whole welcome speech. Now it gets "Yes?".

## Not checked

Any real voice, first of all the user's: 50 calls, and an hour of the sound of a real room with music
and video. Bluetooth headsets. A day of it running.
