# 2026-12-22: Jarvis says when it did not catch something

Quiet speech is sent a second time, whole ([ADR-0026](../adr/0026-a-second-try-for-quiet-speech.md)).

## What went wrong on the way

- **The first loop test heard nothing at all.** The simulated room already turns the voice down to a
  tenth, so the questions were ten times too quiet for the local detector.
- **Four runs at once broke the free quota**, and a refused connection looks like a silent Jarvis. That
  run was thrown away; the bench asks one question at a time and reports lost connections.
- **The apologies were not counted "in a row"**: an answer in between did not start the count again.
- **CodeRabbit found a race the tests had not**: an answer can start before the end of the turn is
  out, and Jarvis would have asked again over its own answer.
- A conversation test had 10 ms to spare on a clock that ticks every 16 ms. It has 50 now.

## Not verified

- Out loud, or with a person's own quiet voice.
- How often it apologises to people talking to each other in a real room.
