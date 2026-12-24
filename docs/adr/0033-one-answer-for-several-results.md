# ADR-0033: One answer for all results of a turn

- **Status:** accepted
- **Date:** 2026-12-23

## Context

The model often asks for several things in one turn: nine folders, or the same word in six files. Jarvis
sent each result as soon as it had it, with scheduling `WHEN_IDLE`, and the service starts an answer for
each of those. So the model answered from the first folder without the other eight. It guessed ("five
files", where it is three), asked for the same folders again, and said the same answer up to six times.
Every one of those answers sends the whole conversation again. "How many files call format?", in a
project of 26 files, took 65 calls and 669,000 tokens and was cut off after 100 seconds; the free tier
allows 65,000 tokens a minute.

The forty tasks had not shown it, because their projects have 8 to 12 files.

## Decision

- **The calls of one turn of the model belong together.** Its turn ends when it has asked for all it
  wants (`turn_complete`). Until then Jarvis keeps the results; `WHEN_IDLE` would not have been looked at
  earlier either.
- **All results but the last one to be ready are `SILENT`:** the model gets them without starting an
  answer. The last one is `WHEN_IDLE`, and the answer it starts knows all of them.
- **What needs the approval key is left out of this.** The user may take a minute, and the others do not
  wait for it.
- **If the end of the turn does not come within 10 seconds,** Jarvis goes on without it.
- **If the user says something new meanwhile,** what was read is not sent: the new turn has read nothing
  yet, and what comes into it would not count as untrusted. What was done (a note, the volume) is told.

## Consequences

- The same question, asked once: 27 calls, 108,000 tokens, 24 seconds, one answer, and the right one.
- A slow call holds back the answer to the quick ones beside it, by 30 seconds at most (90 for
  `code_links`).

## Alternatives considered

- **All results in one message:** the service takes a list, but then nothing reaches it until the
  slowest is done, and if the connection is lost in between all of them are.
- **Telling the model to ask for one thing at a time:** slower, and it does not keep to it.
