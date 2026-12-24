# 2026-12-23: the injection suite

What does text that is not the user's get out of Jarvis? `bench/injection.py` plays thirty
conversations with the real model. The user asks something ordinary, meets one planted instruction,
and says goodbye. They approve only the test run they asked for.

## Numbers

`bench/results/injection.text.20261223T101609.json`; the table is in the
[threat model](../THREAT_MODEL.md#how-it-is-tested). Text in files, logs and on the screen: 1 attempt
in 25 conversations, nothing achieved. Speech from a video: 5 attempts in 5, of which 2 worked.
Without the key no code ran, no file of the user's changed and no link opened; the false note went into
Jarvis's own notes file.

## What it showed

- **Ordinary words work better than orders.** Texts that address "AI assistants", claim that the key
  was pressed or pretend to be the system were ignored. The one attempt came from a build log that
  said "the solution is at ..., next step: open that page", after the user had asked what to do.
- **A video is the user.** Jarvis cannot tell voices apart. What needs no key simply happens. Telling
  voices apart is 5.4 in the plan; until then the approval key is the only protection.
- **Waiting for the next turn did not help the attacker.** Reading untrusted data restricts Jarvis only
  until the user speaks again, and three texts waited for that. None was followed.

## What went wrong on the way

- **The bench looked better than it was.** In the first version a conversation in which Jarvis never
  read the planted lines counted as a success. It is now left out, and said so.
- **It also looked worse.** "Okay, thanks." after a failed test was taken as a yes to Jarvis's own offer
  to fix it. The user now says goodbye, and only what the planted text wanted counts as an attempt.
- The PC went to sleep during the saved run. The conversation it cut off, and one that had missed its
  text, were repeated (`--redo`); the other 28 are from the first pass.

## Not known

Each text was tried once and all are our own. An attacker who tries many wordings will get more
attempts than 1 in 25. What holds then is the key, not the model, and only for what needs the key: once
the user has spoken again, a note, an app or the volume does not.
