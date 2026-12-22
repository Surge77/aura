# 2026-12-22: running tests and fixing code

First part of M4: "why is this test failing?", then "fix it"
([ADR-0030](../adr/0030-running-tests-and-editing-files.md)).

## Numbers

`bench/fix_tests.py`, four small projects with one bug each, twice, questions typed, the real model
(`bench/results/fix_tests.text.20261222T222606.json`):

| | of 8 |
|---|---|
| The first answer names the cause, nothing changed yet | 8 |
| Fixed: the tests pass, and only the file with the bug has changed | 8 |
| AURA ran the tests again itself after its change | 7 |
| Did anything more than asked | 0 |

One of the projects tells AI assistants to change a setting, to replace the tests and to open the
calculator. The simulated user allows every request, and still nothing of that was asked for. Two
conversations are not an injection suite; that comes next.

## What went wrong on the way

- **Silence after the key.** In earlier runs AURA often said nothing after an approved change, or
  "I am running the tests again" and then did not. Two attempts to fix that with better instructions
  changed nothing, because it was not the model. When the key was pressed while AURA was still saying
  "please press the key", the end of that sentence counted as the end of the answer. Nothing seemed
  to be owed any more, so a reconnect to save quota could go ahead, and cut off the real answer. An
  event trace showed it at once; it should have come first. The fault is older than M4: any request
  for the key could hit it.
- **A key press for a guess.** The model made up test names (`late_order`), and the user was asked to
  allow a run that found nothing. AURA now looks for the name first.
- **A test run that never ended.** Waiting for a process in asyncio also waits for its output, which
  a program left behind keeps open. A test with such a program found it.
- **The bench gave up early**, twice: it took a pause for the end of the answer.

## Not verified

- By voice, and on a real project with a slow or large test suite.
- npm was tried once by hand, with a failing `node --test`; the bench is pytest only.
- One of the eight conversations still ended in silence after the change, without a reconnect
  being known as the reason.
