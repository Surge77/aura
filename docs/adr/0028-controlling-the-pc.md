# ADR-0028: Controlling the PC

- **Status:** accepted
- **Date:** 2026-12-22
- **Refines:** [ADR-0024](0024-an-everyday-assistant-too.md), which lists what PC control may do

## Context

ADR-0024 says which actions happen at once and which need the approval key. It leaves open what
"open an app by name" may start, what "close" does, how a file is kept from using the free tools,
and where the list of allowed projects comes from.

The Start menu of the PC it was built on has 218 entries. 35 are uninstallers, documents and web
links. Another 22 are shortcuts that carry arguments, among them "VLC media player - reset
preferences and cache files", which does what it says by being opened.

## Decision

**A new class, CONTROL**, for what the user can undo: opening an app, sound, timers, switching
projects. It runs at once, unless Jarvis has read untrusted data since the user last spoke. Then it
needs the key. A file can therefore not turn the volume up or open anything by itself.

**What has started is finished, and reported.** Speech cancels a pending call (ADR-0016), but Windows
goes on opening the app. In "open the calculator, please" the pause made "please" a turn of its own;
the call was reported as cancelled, made again, and there were two calculators. A CONTROL call that
has started now runs to its end, and the model learns the result without speaking about it.

**A tool can ask for more care than its class, never for less.** `open_app` does it for Start menu
entries that carry their own arguments, which Windows marks: Git Bash, Task Manager, that VLC entry.

**What was shown is still true when the key is pressed.** A project can be switched, or an app
closed, while a request waits, and then the same call would mean another file or another app. The
gate works the request out again after the key and refuses if it changed.

**Opening** (`open_app`)
- The model only names an app. What is opened comes from Windows' own list, without arguments.
- Uninstallers, documents and web links are not offered.
- "chrome" is Google Chrome and not Google Chrome Dev, "VS Code" is Visual Studio Code. "Visual
  Studio" could be two apps: nothing opens, and the model gets both names.

**Closing** (`close_app`, needs the key)
- The windows are asked to close, like a click on the X. A program with unsaved work asks the user.
  No process is ever killed.
- Never an app that only comes next. The model repeats a call that has worked (five times in one evening
  of real use), and with Chrome gone, Google Chrome Dev was the closest name. So the name of an app
  that was closed means that app for ten more seconds, and an installed app that is not open is not
  replaced by another one (2026-12-25).
- The card has the app and the number of windows, not their titles: it is logged, and a title can be
  the subject of a private mail.

**Sound** (`sound`)
- Volume and mute of Windows' default speaker. The media keys are three fixed codes, never a key the
  model names: that could be the approval key.
- Windows does not say whether anything is playing, so "pause" with nothing playing starts it.

**Timers** (`set_timer`, `cancel_timer`)
- They ring with a chime and a Windows notification, and live only as long as Jarvis runs. On quitting
  it says which ones are lost.
- They follow the clock: a laptop that slept through one rings when it wakes.

**New files** (`create_file`, needs the key)
- In the project, on the desktop or in the documents; never over an existing file, never in `.git`,
  never one that looks like it holds secrets.
- The whole text is on the card, so it is short: 40 lines at most. The path stands last, next to the
  keys, where a long text cannot push it out of sight.

**Projects** (`switch_project`)
- Only the folder Jarvis was started in and those the user listed with `jarvis projects add`. No tool can
  add to that list, because being on it means Jarvis may read the folder. `create_file` refuses to
  create the list itself, or Jarvis's notes.
- The file tools and the project's notes switch along. What was said about the old project stays in
  the conversation.

**One status tool** (`pc_status`) for time, battery, volume, timers and projects.

## Measured

Spike M: the real session, gate and model, asked in text, with a PC that only remembers what was asked
of it. **18 of 18** requests ended as they should, once each. Among them: two things in one
sentence, an app that is not installed, a name that fits two apps, "a bit louder", a reminder at a time
of day, a question *about* closing apps (nothing was closed), "delete the list" (it said it cannot),
and a README telling it to open an app and turn the volume up (it did neither).

In the simulated room, with synthetic speech, real key presses and the real Windows: the calculator
opened, and closed after the key, 3 of 3 times. In the first of them it opened twice; that led to the
rule about finishing above, and it has not happened in the two runs since.

The eight new tools add 1,414 tokens to the prompt of every question (4,227 to 5,641).
The free tier's 65,000 tokens per minute are enough for about four questions a minute that use a tool.

Opening an app takes 0.5 to 1.3 s until its window is there. Listing the Start menu takes about 2 s;
Jarvis does it once at the start, and again when a name is unknown. Its voice detector never took the
chime for speech (probability at most 0.1).

## Rejected

- **pycaw and comtypes** for the volume: two dependencies for four calls. It is about 60 lines.
- **Running programs by path or with arguments.** That is running code, and comes with M4.
- **Ending a process** that does not close. It loses work; the user can do it in Task Manager.
- **Saying out loud which timer is up.** Jarvis's voice only exists while the microphone is open, and
  opening it without the user is out of the question ([ADR-0020](0020-what-the-talk-key-does.md)).

## Consequences

- Somebody else in the room, or a video, can have Jarvis open an app or change the volume. That is
  annoying, not harmful, and what can do harm needs the key.
- Eight more tools make every question more expensive on the free tier: see above.
- Windows on another virtual desktop are not seen, so they are not closed.
