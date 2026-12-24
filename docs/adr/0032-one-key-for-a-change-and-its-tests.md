# ADR-0032: One key press for a change and the tests after it

- **Status:** accepted
- **Date:** 2026-12-23

## Context

Fixing a test took three presses of the approval key: run the tests, change the file, run them again
([ADR-0030](0030-running-tests-and-editing-files.md)). The third showed the same command as the first.
It said nothing about the change that would now run, so it was a press without anything to judge, and
such presses teach the user not to read.

## Decision

- **A third tool, `edit_and_test`,** does what `edit_file` and `run_tests` do, one after the other. The
  user sees one card with the whole difference and the exact command, and presses once. The two tools
  stay: not every file has tests, and not every test run follows a change.
- **Its class is EXECUTE,** the stricter of the two, so a policy that ever forbids running code also
  forbids this.
- **It has every check the two have**, before the user is asked and again at the key press. If the file
  has changed since, neither half happens.
- **Only the command on the card runs,** for npm each script by its name. The change itself can be to
  what decides on the command, such as the test script in `package.json`. Jarvis works the command out
  again after the change, and if it is a different one, even one that reads the same, the tests are not
  run: that needs a press of its own.
- **What was changed is always told.** The tests can fail to start, take too long or be stopped by the
  talk key. The file is changed all the same, so the result says that first, and so does the log
  (`half done`).

## Consequences

- A fix takes two presses: so it was for all 7 fixes in 8 conversations with the real model
  (`bench/results/fix_tests.text.20261223T194549.json`).
- The changed code runs without a second question. What it is, the user has just read; what else the
  tests read may have changed, as with `run_tests`.
- One more tool in every conversation, about 200 tokens a turn.

## Alternatives considered

- **Allowing test runs for some minutes after a change:** the model could then run any test at a moment
  the user does not expect.
- **An option of `edit_file`:** a WRITE tool that at times runs code. The class would no longer say what
  a tool can do.
