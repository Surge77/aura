# ADR-0049: Without limits, if the user wants it

- **Status:** accepted
- **Date:** 2026-12-26
- **Goes beyond:** [ADR-0038](0038-full-access-if-the-user-wants-it.md), which only took the questions away.

## Context

With `--full-access` Jarvis no longer asked, but still handed things back: no commands, nothing outside the
project, nothing deleted, "you can do that yourself". The user wants none of that.

## Decision

**`jarvis talk --unlimited`**, or `unlimited = true` with `--save`. It includes full access. The usual start stays
as guarded as it was.

- `run_command`: any PowerShell command. After 20 s the conversation goes on, and Jarvis rings when it is done.
- `delete_files`: anywhere, into the Recycle Bin.
- `rest` can also shut down and restart, after 10 s in which "cancel" stops it.
- Paths may lead anywhere on the PC, for every tool.
- Claude Code runs with `bypassPermissions` instead of a list of what it may do.
- The instructions say: do every step, look at the result, try another way, never leave a step to the user.

**Only for one voice.** Without a voice that was taught ([ADR-0048](0048-two-networks-know-the-voice.md)) it does not start.

**What stays, without a question ever being asked:**

- Every action is written to the log before it happens, or does not happen.
- Commands that wipe a disk or change how Windows starts are refused, and so is deleting Windows, all programs or
  the user's whole folder.
- Deleting by command is sent to `delete_files`, so that it can be undone.
- Files that hold keys and passwords are not read by the file tools, and keys are blanked in what goes to Google.
- Commands do not touch Jarvis's log, settings or the voice.

## Consequences

- **Whoever Jarvis takes for the user can do anything on the PC.** A recording passes, and now and then a stranger.
- The refusals are patterns. They stop a mistake or a misheard word, not somebody who words a command differently:
  a command can read a password file, or delete with a program of its own.
- What a command prints goes to Google, as everything Jarvis reads does.
- `--no-limits` would have been the better name, but Python's argparse reads `--no-` as "off".

## Alternatives considered

- **Making this the default:** the repository is public, and nobody should get this without asking for it.
- **Asking for a few dangerous things:** the user said no to any question. Refusing is clearer than asking.
