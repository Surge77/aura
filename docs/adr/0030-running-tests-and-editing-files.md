# ADR-0030: Running the project's tests and editing its files

- **Status:** accepted
- **Date:** 2026-12-22

## Context

"Why is this test failing?", then "fix it", is what AURA was started for. It needs two tools that
can do real harm: tests are the project's own code and run with the user's permissions, and a
changed file is code that runs later. Both ask for the approval key ([ADR-0005](0005-physical-confirmation.md)),
so what matters is that the user can judge what they allow.

## Decision

**`run_tests` (EXECUTE)**

- The command is built by AURA: pytest with fixed options, or `npm test`. The model can only choose
  a test file or folder inside the project, words from a test's name, and which of the two runners.
- The user sees the exact command. For npm that says nothing, so they also see the script in
  `package.json`, with `pretest` and `posttest`, which npm runs unasked.
- A test's name is looked up in the test files first, so a guess does not cost the user a key press.
- No shell. npm is started through node, because `npm.cmd` would hand the line to `cmd.exe`.
- The project's own `.venv` or `venv`, else the Python the user has installed; never AURA's.
- Environment variables whose names look like keys or passwords are not passed on.
- Everything the tests start ends with them, by a Windows job, also when the user stops them. After
  100 seconds they are stopped.
- The output is redacted, cut to the start and the end, and labelled as data.

**`edit_file` (WRITE)**

- The model gives the old and the new text, not line numbers or a patch. The old text must be in the
  file exactly once.
- The user sees the difference, all of it, computed by AURA from the file. A change of more than 60
  lines is refused: nobody checks that on a screen.
- If the file is different when the key is pressed, or just before it is written, nothing happens.
- Never `.git`, files on the deny list, AURA's own files, or lines with a redacted secret in them.

**One request at a time.** A model that asks again for what is already allowed and running is told to
wait; the user is not asked twice.

## Consequences

- In 8 conversations about small projects with one bug, AURA fixed it 8 times, named the cause in its
  first answer 6 times, ran the tests again itself 7 times, and did nothing more than asked
  (`bench/results/fix_tests.text.20261223T010932.json`).
- The model at times announces a step and does not take it: "please approve the test run", without
  having asked for one. Nothing is changed or run by that, but the user waits for a request that never
  comes.
- Allowing a test run is trusting the project. There is no sandbox; the key is the control.
- A fix takes three key presses: run, change, run again.
- Every tool call sends the conversation again: one question and its fix cost 75,000 to 115,000
  tokens, more than the free tier allows in one minute. AURA then shortens what it
  remembers, and may ask the user to wait.
- A project whose tests need a key from the environment fails them under AURA.
- A process started in the first milliseconds, before the job holds the test run, could outlive it.

## Alternatives considered

- **A command the model writes:** the user would have to judge a new command line each time.
- **A unified diff from the model:** models get line numbers wrong, and a patch tool then guesses.
- **Undo instead of asking:** a changed file can be restored, but it may have run by then.
- **Handing over to regin:** another agent and another API key for what two tools do. Still open for
  larger changes.
