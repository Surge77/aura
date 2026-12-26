# ADR-0044: Big coding tasks go to Claude Code

- **Status:** accepted
- **Date:** 2026-12-26

## Context

Jarvis fixes a line or two, one change for one press of the key. For "add a login page" its voice model is the
wrong tool: it is built to answer quickly, and a conversation is no place to wait ten minutes. The user has
Claude Code, which does such work alone.

## Decision

**`ask_claude_code` starts it in the open project with the task, and the conversation goes on.** One task at a
time. When it is done, a notification and a chime tell the user, and its last words are on the display.
`claude_code_status` says what it is doing, what it did, or stops it. Both tools are only there if
`claude.exe` is installed.

**It is an EXECUTE action.** The user sees the whole task and the folder, and presses the key, once for
everything it then does. With `--full-access` it starts at once.

**It gets fewer rights than it could have.** It may change files in the project and run the tests (pytest, `npm
test`) and look at git. It may not commit, push, or delete files; what else needs a permission is refused,
because nobody is there to give it. The user's own Claude settings hold as well.

**The task goes in as input, not on the command line**, so that no task can be read as an option.

**It uses the user's Claude plan.** Variables that sound like keys are not passed on, as with every program Jarvis
starts, so `ANTHROPIC_API_KEY` cannot run up a bill by the call.

**It ends with Jarvis**, after an hour at the latest, and with everything it started.

## Consequences

- Tried with the real voice model and Claude Code's smallest model on a small calculator
  (`spikes/results/q_claude_code.live.20261226T005118.json`): both tasks came out right, with passing tests and
  nothing committed, after 28 and 23 s. A failing test Jarvis fixed itself, and "What is Claude Code?" was
  answered, not handed on. The file counts the second task as wrong, because Jarvis spelled out "the same for
  division" where the check wanted `follow_up`. `follow_up` was
  tried by itself: Claude Code knew what it had been asked before. A bigger project has not been tried.
- It works in the user's own copy of the project. Changes not yet committed get mixed with its own.
- The rights are patterns for commands, not a wall. A test it writes may do anything the user can, and it runs the
  tests itself. The control is the key at the start, and with `--full-access` nothing.
- What it says is untrusted, like any program's output. It goes to Google when the user asks about it.
- Jarvis cannot say aloud that it is done outside a conversation: its voice only exists in one.
- Claude Code installed with npm is a batch file, which needs a shell, and is not used.

## Alternatives considered

- **Its own worktree and branch:** nothing gets mixed, but then the user has to find the work and merge it, by
  voice.
- **All rights:** faster, and one misheard sentence away from losing work.
