# ADR-0035: The display has the main thread, Jarvis another; no qasync

- **Status:** accepted; replaces the qasync part of [ADR-0010](0010-hud-pyside6-qasync.md)
- **Date:** 2026-12-24

## Context

ADR-0010 chose PySide6 and qasync, which runs asyncio on Qt's own loop. Before adding either we
looked at them again. qasync asks for sockets every 10 ms, costs CPU while nothing happens, and has
one maintainer. Above all, with one loop a slow redraw delays the audio. Qt's own QtAsyncio is a
preview without subprocesses, which Jarvis needs to run tests.

## Decision

- **Two threads.** Qt needs the main one. The core runs as before, with `asyncio.run`, in a second.
  What is shown is one immutable `View`, sent across as a Qt signal; what the user clicks comes back
  through `Controls`, with `call_soon_threadsafe`. Nothing else is shared.
- **PySide6-Essentials 6.12.1, as the extra `hud`** (LGPL-3.0, no known vulnerabilities, one
  dependency, 224 MB). Without it Jarvis prints everything in the terminal, as before.
- **Captions and the card are two windows.** The mouse goes through the captions. Neither ever takes
  the keyboard, so Enter in another program cannot say yes.
- **A click on Allow counts only when the request could be read:** 0.7 s after it was drawn, and
  after scrolling through it, without a gap, if it is long. It also names the request it is for: a click on a request
  that is over does nothing. After Jarvis has read a file or the screen, Allow is not highlighted.
- **Words appear when they are spoken,** not when they arrive, which is seconds earlier. What was
  interrupted is never shown.
- **Windows leaves both windows out of pictures and shared screens.** So the look key does not send
  Jarvis its own captions. `--recordable` turns this off, for a demo.
- **Look:** Windows 11's own flyouts, light or dark as set in Windows, above the taskbar. The
  user chose it on 2026-12-24 over a pill at the top of the screen and a stack in the corner.

## Consequences

- Measured on the development PC: 0.2 % of a core while nothing is shown, as without a display;
  1.6 % while listening, 2.5 % while speaking. A 10 ms beat on the core's loop was as punctual with it
  (99 % within 16 to 19 ms) as without (17 ms). One run of 8 s each.
- Ctrl+C has to be passed on by hand: Python only notices it when Qt lets it, so a timer does, five
  times a second.
- The tray has no "look at my screen": its menu would be what is in front.

## Alternatives considered

- **qasync, QtAsyncio:** see above.
- **A second process:** safest for the audio, but clicks and views would need a protocol of their own.
- **tkinter, or Win32 alone:** no dependency, but text layout, scaling and drawing by hand.
