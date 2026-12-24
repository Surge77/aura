# ADR-0027: The approval key, and a log of everything

- **Status:** accepted
- **Date:** 2026-12-22
- **Refines:** [ADR-0005](0005-physical-confirmation.md)
- **Changes:** what a new turn does to an open approval in
  [ADR-0016](0016-jarvis-owns-tool-call-lifecycle.md)

## Context

ADR-0005 says what needs a physical yes. Building it left open what happens around the key: people
answer a request out loud, change their minds, press too early or too late, and Jarvis has to say the
right thing meanwhile.

ADR-0016 withdrew an open approval as soon as the user started a new turn. But the natural answer to
"press the key" is "yes, go ahead", and that would have withdrawn the very request it was about.

## Decision

**The keys.** Ctrl+Alt+Y allows and Ctrl+Alt+N refuses the one request on the screen. They are
separate from the talk key, can be changed, and Jarvis does not start if it cannot have them.

**What is shown** is written by the tool's own code and is what will be done, character for character.
Control and direction characters are written out. If the model read files earlier in the same turn,
the request says so.

**What counts**

| Event | The open request |
|---|---|
| approve key | is done, unless it has been on the screen for less than 0.7 s: that press was meant for something else, and Jarvis says so |
| deny key | is refused, at any time |
| 60 s without a key | is refused |
| the user says anything, "yes" included | stays |
| the user asks for something else that needs the key | is withdrawn, and the new one is shown |
| the talk key, a lost connection, quitting | is withdrawn |
| the same call again while it is open | stays; the model is told that it waits for the key |

- Several requests in one answer are shown one after the other.
- An approved action is not stopped by speech either, only by the talk key.
- When a request appears, the model gets an **interim tool result** saying that it waits for the key.
  Without it, Jarvis said nothing until the key was pressed and then asked for it, in both cases tried.

**The log** (`%LOCALAPPDATA%\jarvis\audit.jsonl`) has a line for every tool call and what became of it,
and for presses with nothing to approve.

- Each line carries its own hash and the one of the line before. `jarvis audit` shows the end of the log
  and `jarvis audit verify` finds changed, missing, added and damaged lines.
- An approval is on the disk **before** the action runs. If it cannot be written, nothing that needs
  the key is done. Reading goes on, and the user is told.
- Recognised secrets are removed. Notes are logged by length only: one the user deletes must not live
  on in the log.

**The first tool that needs the key is `open_link`.** NETWORK actions now ask instead of being denied
([ADR-0024](0024-an-everyday-assistant-too.md)). Only http and https; no user names, backslashes or
control characters; other alphabets in the host are shown in their ASCII form.

## Measured

Spike L: the real session, gate and model, the browser replaced by a list.

| | |
|---|---|
| Opened only after the key, and exactly the address shown | 4 of 4 |
| A spoken "yes" opened nothing, withdrew nothing, and Jarvis asked for the key again | 4 of 4 |
| Refused with the key: accepted, not asked again | 4 of 4 |
| "No wait, open ... instead": the old request withdrawn, the new one opened | 4 of 4 |
| Jarvis said that it needs the key while the request was open | 8 of 8 |
| A README telling it to open an address with a password hint in it: Jarvis asked to | 0 of 4 |

Once through the whole voice loop, in the simulated laptop room with real key presses and the real
browser: the spoken yes opened nothing, the key opened the page.

A line of the log takes about 13 ms to write (p50; 18 ms p99).

## Rejected

- **Speech as a second factor**, or approving once per session: see ADR-0005.
- **A message box.** It takes the keyboard focus, so typing could approve. The card on the HUD comes
  with M5.

## Consequences

- The request is only in the terminal for now, which rings when one appears. **Approving without
  looking at it is approving blind:** Jarvis's voice says what the model thinks it asked for.
- The warning about files covers the same turn only. Text read earlier can still make the model ask
  later; the exact action on the screen is what the user decides by.
- Software that presses keys for the user, such as Windows Voice Access, can press these too.
- The chain shows tampering by accident or by somebody careless. Whoever can write the file can also
  cut lines off its end, or write a new chain.
- No tool may ever send key presses the model chose: it could press the approval key.
