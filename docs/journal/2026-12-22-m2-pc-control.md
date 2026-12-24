# 2026-12-22: controlling the PC

The last part of M2: Jarvis opens and closes apps, controls the sound, sets timers, creates files and
switches projects ([ADR-0028](../adr/0028-controlling-the-pc.md)).

## What the PC taught

- **The Start menu is not a list of apps.** Uninstallers, help files and web links are in it, and
  shortcuts that act by being opened. The first idea, "open what Windows lists", was too simple.
- **Windows' names are not the user's.** File Explorer calls itself "Windows Explorer", and a
  Calculator that is still starting is "Application Frame Host".
- **Similar spelling is a bad guess.** "vs code" came out closest to Discord. Initials are now
  understood, and anything unclear goes back to the model as a choice.

## What went wrong on the way

- **Two calculators.** "Open the calculator, please" has a pause in it, so "please" became a turn of
  its own and cancelled the call, while Windows was already opening the app. Told "cancelled", the
  model asked for it again. Only the voice run showed it; in text everything was fine.
- **A yes for something else.** A file waiting for the key was tied to the open project, and the
  project could be switched meanwhile: the file would have landed where the user did not see it go.
  Found on reading the code again. The gate now works out the request again after the key.

## Checked by hand

- Calculator, Settings, Character Map, Notepad and Terminal open and close; the volume was changed,
  muted and put back; a timer's notification was seen on the screen.
- The whole loop in the simulated laptop room, with synthetic speech, real keys and the real
  calculator, three times. A scratch script drove it; no result file was kept.

## Not verified

- With a person's own voice, out loud.
- A file on a desktop that OneDrive has moved, a PC without a speaker, and an app that runs as
  administrator.
- The media keys with a real player: they were only sent to the stand-in.
