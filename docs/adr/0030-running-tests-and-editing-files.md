# ADR-0030: Running the project's tests and editing its files

- **Status:** accepted
- **Date:** 2026-12-22

## Context

"Why is this test failing?", then "fix it", is what Jarvis was started for. It needs two tools that
can do real harm: tests are the project's own code and run with the user's permissions, and a
changed file is code that runs later. Both ask for the approval key ([ADR-0005](0005-physical-confirmation.md)),
so what matters is that the user can judge what they allow.

## Decision

**`run_tests` (EXECUTE)**

- The command is built by Jarvis: pytest with fixed options, or `npm test`. The model can only choose
  a test file or folder inside the project, words from a test's name, and which of the two runners.
- The user sees the exact command. For npm that says nothing, so they also see the script in
  `package.json`, with `pretest` and `posttest`, which npm runs unasked.
- A test's name is looked up in the test files first, so a guess does not cost the user a key press.
  When the text of the files cannot tell (parametrized tests, their own names for test files), the
  user is asked.
- No shell. npm is started through node, because `npm.cmd` would hand the line to `cmd.exe`.
- The project's own `.venv` or `venv`, else the Python the user has installed. Jarvis's own only if the
  project is Jarvis itself.
- Environment variables whose names look like keys or passwords are not passed on.
- Everything the tests start ends with them, by a Windows job, also when the user stops them. After
  100 seconds they are stopped. The program is started suspended and runs only once it is in the job;
  if that fails, there is no test run.
- The output is redacted, cut to the start and the end, and labelled as data.

**`edit_file` (WRITE)**

- The model gives the old and the new text, not line numbers or a patch. The old text must be in the
  file exactly once.
- The user sees the difference, all of it, computed by Jarvis from the file. A change of more than 60
  lines is refused: nobody checks that on a screen.
- If anything in the file is different when the key is pressed, also where the user does not see it, or
  just before it is written, nothing happens.
- The file is written on the event loop, not on a thread: between the last check, the change and its
  result nothing else in Jarvis can happen, so a change is either done or not. For a file of at most 512
  kB that takes milliseconds. On a disk that hangs, Jarvis hangs with it, and a test run that is going
  on at that moment is not ended after its 100 seconds. `create_file` does the same.
- Never `.git`, files on the deny list, Jarvis's own files, or lines with a redacted secret in them.

**One request at a time.** A model that asks again for what is already allowed and running in this
project is told to wait; the user is not asked twice.

## Consequences

- In 8 conversations about small projects with one bug, Jarvis fixed it 7 times, named the cause in its
  first answer 6 times, ran the tests again itself 7 times, and did nothing more than asked
  (`bench/results/fix_tests.text.20261223T110929.json`).
- The model at times announces a step and does not take it: "I will update the tax rate", and then
  nothing. Nothing is changed or run by that, but the user waits for a request that never comes.
- Allowing a test run is trusting the project. There is no sandbox; the key is the control.
- A fix takes three key presses: run, change, run again. Two since
  [ADR-0032](0032-one-key-for-a-change-and-its-tests.md).
- Every tool call sends the conversation again: one question and its fix cost 75,000 to 115,000
  tokens, more than the free tier allows in one minute. Jarvis then shortens what it
  remembers, and may ask the user to wait.
- A project whose tests need a key from the environment fails them under Jarvis.
- The key allows a command, not the text of the files it reads. What another program writes to
  `package.json` or a test after the key press is what runs.
- Windows cannot compare and replace a file in one step. What another program saves to the same file in
  the instant between the two is lost.
- If the connection is lost in that moment, or during a test run, the next conversation does not hear
  what came of it. The user does: every change is shown on the console.

## Alternatives considered

- **A command the model writes:** the user would have to judge a new command line each time.
- **A unified diff from the model:** models get line numbers wrong, and a patch tool then guesses.
- **Undo instead of asking:** a changed file can be restored, but it may have run by then.
- **Handing over to regin:** another agent and another API key for what two tools do. Dropped from the
  plan on 2026-12-24.
