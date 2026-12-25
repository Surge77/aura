# ADR-0046: Jarvis goes on when an audio device goes

- **Status:** accepted; changes one point of [ADR-0020](0020-what-the-talk-key-does.md)
- **Date:** 2026-12-26

## Context

PortAudio lists the devices once, and a stream stays with its device. When a headset was unplugged, Jarvis said
"Restart Jarvis to pick another" and was deaf from then on. Since it can start with Windows
([ADR-0039](0039-started-by-windows.md)), there may be no terminal to restart it from, and nobody who
reads the notice. Headphones connected at noon were not used at all.

## Decision

**When a device is gone, Jarvis takes what Windows' default is then.** The conversation closes, and the user is
told. If it waits for "Hey Jarvis" it looks at once and then every 3 seconds, until there is a microphone.
With the talk key alone, the next press looks.

**When Windows' default changes, Jarvis follows**, between two conversations and not during one. Windows is
asked every 3 seconds while Jarvis waits for its name, and at every press.

**A microphone that sends nothing for 3 seconds counts as gone.** An open one sends a hundred frames a second,
also of silence. After sleep, streams can stop without a word.

**The echo canceller follows too:** on for speakers, off for headphones, unless `--echo` says otherwise.

A device chosen with `--microphone` or `--speaker` stays the choice: Jarvis waits until it is back.

## Consequences

- To see new devices, PortAudio has to be ended and started again. That is only possible without open streams,
  so Jarvis closes its own first (`audio/following.py`).
- On the user's laptop, with a loss that was only simulated, the microphone was back after 0.6 s, and after a
  press everything after 0.9 s. **No headset was unplugged for this**, and the PC was not sent to sleep.
- Asking Windows for its defaults takes 14 ms.
