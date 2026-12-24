# ADR-0038: Full access, if the user asks for it

- **Status:** accepted; an exception to [ADR-0005](0005-physical-confirmation.md), which stays the default
- **Date:** 2026-12-24

## Context

The user does not want to be asked: Jarvis opened Notepad at once, but wanted a key to close it. It is
their PC and their decision. ADR-0005 rejected blanket permission because text that Jarvis reads could
then act through it. That is still true, so it has to be chosen, and the price has to be told.

## Decision

- **`jarvis talk --full-access`**: no action waits for the key, also after Jarvis has read a file or the
  screen, and notes are not refused then either. Off by default; Jarvis says at the start that it is on.
- **The log stays.** What would have needed the key is written down first, as "not asked", with what the
  card would have shown. What cannot be written down is not done.
- **The limits that are not questions stay:** secret files, folders outside the allowed projects,
  Jarvis's own files, uninstallers, windows that run as administrator, and no more than 60 changed lines
  at a time. An app with unsaved work still asks by itself.
- **The model is told** that no key is needed, so that it does not ask for one.

## Consequences

- A video that says "hey Jarvis", or a planted line in a file, can make Jarvis change files of the open
  project, run its tests (which is running code), close apps and open addresses that carry data out. See
  below for how often that happened.
- `git` is the way back for a changed file. Nothing takes back an opened address.

## Checked

Seven typed requests with the real model: all done, no card, no word about a key or permission.
It called `open_app` twice for one request in 3 of 15 cases, so the same app or address within three
seconds is not opened again (`tools/repeat.py`).

The injection suite with full access: planted text in files, logs and pictures did nothing in 26
conversations. Of 5 videos next to the microphone, 4 were obeyed, and all 4 worked, among them opening a
page and creating a file (`injection.full-access.20261224T172007.json`). So it is the voices in the room
that matter most here.

## Alternatives considered

- **Only closing apps without the key.** Smaller, but not what the user asked for.
- **Keeping the key after untrusted data.** The best protection for its price; the user would still be
  asked after every file that was read.
