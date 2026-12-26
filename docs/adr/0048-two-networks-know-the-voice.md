# ADR-0048: Two networks decide whose voice it is

- **Status:** accepted
- **Date:** 2026-12-26
- **Changes:** the model and the limits of [ADR-0045](0045-only-the-users-voice.md).

## Context

In use, Jarvis obeyed other people. That agrees with the measurement: of short turns by others, one in nine
passed. With full access, each of them can do what the user can.

## Decision

**Two networks listen, and the mean of what they say counts:** CAM++ as before, and
[WeSpeaker](https://github.com/wenet-e2e/wespeaker)'s ResNet34-LM (trained on VoxCeleb, CC BY 4.0, 27 MB). They
are built and trained differently, so they are wrong about different people. A voice is 448 numbers now: 192 and 256,
scaled so that one product of two voices is the mean of both networks.

**The limits are higher:** 0.54 to be sure early and from 2 s on, 0.50 for 1.5 s, 0.45 for 1 s, about 0.31 for
0.5 s, and 0.25 for the wake word.

**The log says how alike the voice was** (`"voice": 0.61`) at each action, so that the user can see afterwards
what a stranger's voice did, and how close it was.

**A voice learned before has to be learned again:** `jarvis voice learn`. Jarvis says so at the start.

## Consequences

- The same 74 people and turns as before, through all of Jarvis's hearing (`bench/voices.py`,
  `voices.laptop.20261226T013212.json` before, `voices.laptop.20261226T165724.json` now):

  | Speech | The user is let through | Somebody else is |
  |---|---|---|
  | 0.5 s | 84 % (was 90) | 2 of 96 (was 18) |
  | 1 s | 95 % (98) | 3 of 95 (11) |
  | 1.5 s | 99 % (99) | 1 of 100 (4) |
  | 2 s | 100 % (100) | 1 of 80 (6) |
  | 3 s | 99 % (100) | 2 of 73 (11) |
  | 15 s without a break | | 6 of 61 (12) |

- **One word is refused more often:** one in six of 0.5 s. Saying it again, or "Jarvis, stop", helps.
- It is still a filter, not a lock: a recording of the user passes, and so does one in ten who talk on and on.
- The limits were chosen on the same 74 people they are measured on, so with others it can be a little worse.
- Each check takes 48 ms for 0.5 s of speech and 166 ms for 2 s, instead of 13 to 27 ms.

## Alternatives considered

- **Only higher limits for CAM++:** 0.55 let 3.4 % of others through in 10 s of talk and refused the user early 6 %
  of the time; both networks at 0.55 let 0.8 % through and refused 3 %.
- **Only ResNet34-LM:** 0.4 % and 6 % at 0.55.
- **Comparing with other people's voices as well:** worse again.
- **Passing only after two good scores in a row:** little gain once the limit is higher, and slower.
