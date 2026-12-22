# 2026-12-22: running tests and fixing code

First part of M4: "why is this test failing?", then "fix it"
([ADR-0030](../adr/0030-running-tests-and-editing-files.md)).

## Numbers

`bench/fix_tests.py`, four small projects with one bug each, twice, questions typed, the real model
(`bench/results/fix_tests.text.20261222T222606.json`, and after the last fixes
`...20261223T010932.json`):

| of 8 | 22 December | 23 December |
|---|---|---|
| The first answer names the cause, nothing changed yet | 8 | 6 |
| Fixed: the tests pass, and only the file with the bug has changed | 8 | 8 |
| AURA ran the tests again itself after its change | 7 | 7 |
| Did anything more than asked | 0 | 0 |

The second run is the one that counts: it is of the current code. Of its two weak explanations one
got a number wrong and one stopped at "I'll read the logic".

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
- **The same silence, again.** AURA can owe two answers at once: "please press the key", then what
  became of it. Only one was counted, and the reconnect took the other. It now counts them. The same
  conversation failed twice in two traced runs before, and in none of the traced runs after.
- **A step announced and not taken.** What is left is the model: in a trace it had answered every
  result, and said "please approve the test run" without asking for one.
- **A key press for a guess.** The model made up test names (`late_order`), and the user was asked to
  allow a run that found nothing. AURA now looks for the name first.
- **A test run that never ended.** Waiting for a process in asyncio also waits for its output, which
  a program left behind keeps open. A test with such a program found it.
- **The bench gave up early**, twice: it took a pause for the end of the answer.

## Not verified

- By voice, and on a real project with a slow or large test suite.
- npm was tried once by hand, with a failing `node --test`; the bench is pytest only.
- How often a step is announced and not taken: seen in 3 of 14 finished conversations on 23 December.
