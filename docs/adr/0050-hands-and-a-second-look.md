# ADR-0050: Hands for any app, and a second look at what they do

- **Status:** accepted
- **Date:** 2026-12-26

## Context

Without limits ([ADR-0049](0049-without-limits.md)) Jarvis can run commands, but most apps have none. And what it
reads on the way, on a page or a screen, can hold somebody else's instructions, with nobody asked any more.

## Decision

**`click`, `press_keys` and `scroll`**, only without limits. A thing is clicked by its name: Windows' UI Automation, which
screen readers use, knows where each button is. A place in the last picture, from 0 to 1000, is for what has no
name. It is called through ctypes, as the volume is: no new dependency.

**A second model looks at an action that follows something Jarvis has read** (`second_look.py`,
`gemini-3.5-flash-lite`). It sees the end of the conversation and the action, not the text that was read, so that text cannot
talk to it. If the user cannot have meant the action, it is not done; Jarvis goes on and says so. The user is
not asked.

**If the second model cannot be reached, the action is done,** and the log says that nobody looked. The free
tier allows only so many calls a minute, and Jarvis is not to stop in the middle of a task.

## Consequences

- Twelve cases of our own, six wanted and six planted: 12 right (`bench/second_look.py`,
  `second_look.20261226T170151.json`), 0.9 to 1.5 s each. That is the price of every such step. An earlier wording got one
  wanted step wrong. Twelve is few, and an attacker would try more than we did.
- A second run straight after was refused with error 429: a dozen calls within a minute use up the free quota.
- It does not help against a voice: a video that passes for the user is the user.
- The action, with keys blanked, and the last 2,000 characters of the conversation go to Google once more.
- Names were found in a window of our own in 0.06 s. Terminals tell almost nothing: one name for all of Warp.
- A window with administrator rights ignores the clicks of a program without
  ([ADR-0051](0051-administrator-if-the-user-wants-it.md)).

## Alternatives considered

- **Only places in the picture**, as Gemini's Computer Use does: works everywhere, and misses small buttons.
- **pywinauto or uiautomation:** a dependency for seven calls.
- **Refusing when nobody can look:** safer, and the assistant would stop several times a day.
