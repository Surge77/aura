# ADR-0041: Jarvis can look at the screen when it is asked to

- **Status:** accepted
- **Date:** 2026-12-25
- **Refines:** [ADR-0029](0029-the-look-key.md). The look key stays; "the model has no tool for it"
  does not.

## Context

ADR-0029 gave the model no tool, for two reasons: a picture inside a tool result is too blurred to read, and
without a tool nothing the model reads can make it look. Since then the user talks without touching the
keyboard: "hey Jarvis, what does this error mean?" was answered with "press the look key".

## Decision

- **`look_at_screen` takes one picture, and the picture is sent as a turn of its own**, right after a
  silent result. Three ways were tried with `gemini-4-live` (`spikes/o_look_tool.py`), six questions each:

  | The picture is sent | Right | Calls |
  |---|---|---|
  | before the result, in the user's turn | 1 of 6 | asks for it twice, then makes up what it says |
  | after a result that is to be answered | 6 of 6 | asks for it twice in 5 of 6, starts to answer twice |
  | after a silent result | 6 of 6 | once |

- **It has a class of its own, SCREEN, and that needs the approval key.** With `--full-access` it happens at
  once, like everything else.
- **What the look key checks, it checks:** no picture if the title of the window in front names a file
  that may hold secrets, or if the picture cannot be logged first. The user is told of every look.
- **The model counts as having read untrusted data** until the user speaks again.
- **If it asked for other things in the same turn, the picture goes last**, after their results, so that one
  answer knows everything. It waits at most ten seconds for them.
- **If the user goes on talking meanwhile, the picture is not sent.**

## Consequences

- @@RESULT@@
- With `--full-access`, a voice in the room, or a text the model has read, can make Jarvis send a picture of
  the screen to Google. Nowhere else: but the same text can also have it open an address.
- The look key is still the one to use for what is only there for a moment: it takes the picture when it is
  pressed, and not some two seconds after the question.
- A picture costs about 2,400 tokens, and stays in the conversation until it is compressed away.

## Alternatives considered

- **The live video channel** (ADR-0029): cheaper, but it cannot carry the note that says that what is in the
  picture is data.
- **A picture with every question:** 2,400 tokens each time, and the screen would leave the machine
  although nobody asked about it.
