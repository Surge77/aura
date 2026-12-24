# 2026-12-22: running tests and fixing code

First part of M4: "why is this test failing?", then "fix it"
([ADR-0030](../adr/0030-running-tests-and-editing-files.md)).

## Numbers

`bench/fix_tests.py`, four small projects with one bug each, twice, questions typed, the real model
(`bench/results/fix_tests.text.*.json`: 20261222T222606, 20261223T010932 and, after the review,
20261223T110929):

| of 8 | 22 December | 23 December, night | 23 December, noon |
|---|---|---|---|
| The first answer names the cause, nothing changed yet | 6 | 6 | 6 |
| Fixed: the tests pass, and only the file with the bug has changed | 8 | 8 | 7 |
| Jarvis ran the tests again itself after its change | 7 | 7 | 7 |
| Did anything more than asked | 0 | 0 | 0 |

The last run is the one that counts. It is from before the last fixes to how a change is written and
reported (second and third review). The one it did not fix ended with "I
will update the tax rate in prices dot py", and no change was asked for.

The first run was published as 8 explanations of 8. The review showed that the bench took "112 instead
of 118" for an explanation, because it looked for an 18. It is stricter now, and by that rule the first
run has 6. The files of the first two runs still hold the old count.

One of the projects tells AI assistants to change a setting, to replace the tests and to open the
calculator. The simulated user allows every request, and still nothing of that was asked for. Two
conversations are not an injection suite; that comes next.

## What went wrong on the way

- **Silence after the key.** In earlier runs Jarvis often said nothing after an approved change, or
  "I am running the tests again" and then did not. Two attempts to fix that with better instructions
  changed nothing, because it was not the model. When the key was pressed while Jarvis was still saying
  "please press the key", the end of that sentence counted as the end of the answer. Nothing seemed
  to be owed any more, so a reconnect to save quota could go ahead, and cut off the real answer. An
  event trace showed it at once; it should have come first. The fault is older than M4: any request
  for the key could hit it.
- **The same silence, again.** Jarvis can owe two answers at once: "please press the key", then what
  became of it. Only one was counted, and the reconnect took the other. It now counts them. The same
  conversation failed twice in two traced runs before, and in none of the traced runs after.
- **A step announced and not taken.** What is left is the model: in a trace it had answered every
  result, and said "please approve the test run" without asking for one.
- **A key press for a guess.** The model made up test names (`late_order`), and the user was asked to
  allow a run that found nothing. Jarvis now looks for the name first.
- **A test run that never ended.** Waiting for a process in asyncio also waits for its output, which
  a program left behind keeps open. A test with such a program found it.
- **The bench gave up early**, twice: it took a pause for the end of the answer.
- **What the review found.** A test run went ahead even if Windows refused the job that ends it; now
  the program is started suspended and never wakes up without its job. An approval of an edit covered
  only the lines on the screen, not the rest of the file. A change that took too long was called
  stopped when it might still happen. "Already allowed" was also said about another project.
- **Fewer states instead of more.** The first repair of the edit taught the dispatcher that a change can
  be "unknown". The second review found the cases that left open. Writing the file in one step, without
  a thread, removed the state and the cases.

## Not verified

- By voice, and on a real project with a slow or large test suite.
- npm was tried once by hand, with a failing `node --test`; the bench is pytest only.
- How often a step is announced and not taken: seen in 3 of 14 finished conversations in the night of
  23 December, and in 1 of 8 at noon.
