# ADR-0039: Options are said once, and Windows can start Jarvis

- **Status:** accepted
- **Date:** 2026-12-25

## Context

An assistant that has to be started from a terminal, with four options, is not there when it is needed.
A day of real use was five starts by hand.

## Decision

- **`jarvis talk ... --save` remembers the options** in `%APPDATA%\jarvis\settings.toml`, and from then
  on `jarvis talk` is enough. The command line wins over the file, so every switch has a way back:
  `--no-wake`, `--no-full-access`. A trace is never remembered.
- **No tool can write that file.** It can say that nothing needs the user's key, so it is one of
  Jarvis's own files, like the list of allowed projects.
- **A setting that cannot be used stops the start**, with the reason. A misspelt `full_acess` that is
  ignored would leave the user believing something that is not so.
- **`jarvis startup on`** adds a value to the user's own `Run` key, and an entry in the Start menu.
  No administrator rights, nothing for other users, and Task Manager lists it under Startup apps, where
  it can be switched off too. `jarvis startup off` removes both.
- **Without a terminal, nothing that is said is kept.** `pythonw.exe` runs `jarvis.windowless`: what
  would be printed goes nowhere, errors go to a file, and only a reason not to start is shown, in a
  message. It needs the display, because its ring in the tray is then the only way to quit.
- **Python runs isolated** (`-I`), so that a file called `json.py` in the current folder is not run.
- **At login it waits** for a microphone and a speaker, up to 90 seconds: a wireless headset comes
  later than the desktop.
- **Only one Jarvis at a time.** Two would both answer.

## Consequences

- With `--wake`, the microphone is open from login on. What it hears stays on the PC until the
  name is said, as before.
- With `--full-access` as well, any voice in the room can act on the PC for as long as it is on, not
  only while a terminal is open.
- The `Run` value holds the path of this copy of Jarvis. If the folder moves, run
  `jarvis startup on` again.

## Alternatives considered

- **The Startup folder:** one shortcut for both, but Task Manager shows it by the name of the program,
  which would be Python.
- **A Windows service:** runs without a user, so it has no microphone and no desktop.
- **The Task Scheduler:** can restart it after a crash, but is out of sight for most people.
