# 2026-12-22: the approval key

Jarvis can now ask for a key press, and writes down everything it does
([ADR-0027](../adr/0027-the-approval-key-and-the-log.md)). `open_link` is the first tool that needs it.

## What went wrong on the way

- **Jarvis waited in silence and then asked for the key it had just been given.** The model speaks about
  a tool only once a result comes. It now gets an interim result as soon as the request is shown.
- **The plan would have punished a polite user.** ADR-0016 withdrew an open approval on any new turn,
  so "yes, go ahead" would have cancelled the request.

## Checked by hand

`jarvis talk` with real key presses: both keys arrive, are logged, and approve nothing when nothing is
open. Then the whole loop in the simulated laptop room, with synthetic speech, real keys and the real
browser: a spoken "yes" opened nothing, the key opened the page. A scratch script drove it; no result
file was kept.

## Not verified

- With a person's own voice, out loud.
- In one of the spike's answers the model's caption ended in a scrap of its own instructions. Not seen
  again; nothing in Jarvis adds such text.
- Whether planted text gets Jarvis to ask for the key more often than in spike L's few runs; the
  injection suite (M4) measures that.
