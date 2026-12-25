# ADR-0042: Reminders outlive Jarvis

- **Status:** accepted
- **Date:** 2026-12-26
- **Refines:** [ADR-0028](0028-controlling-the-pc.md), which let timers end with Jarvis and go 24 hours ahead.

## Context

A timer lived in memory. After a restart of the PC, or an update of Jarvis, "remind me tomorrow at nine" was
gone, and the user learned of it only from a line in a terminal that was closing.

## Decision

- **Timers are kept in `timers.json`** next to Jarvis's other files in `%APPDATA%\jarvis`, written whole at
  every change. No tool can change that file directly.
- **They can be a year ahead.** `set_timer` takes a day in words: today, tomorrow, a weekday, or a date.
  Jarvis works out which date a weekday is; the model is not asked to count.
- **What came due while Jarvis was off is shown at the next start**, all of it in one notification, with the
  time it was for.
- **A reminder that cannot be saved is not set**, and the user hears why. One that would be forgotten is
  worse than none.
- **A file that cannot be read is renamed, not overwritten**, and the user is told its name.
- **It is saved after it has rung:** after a crash in between, a reminder comes twice rather than never.

## Consequences

- A reminder rings only while Jarvis runs, or when it next starts. `jarvis startup on` closes most of that
  gap; nothing rings while the PC is off or asleep.
- What a reminder is for is in a plain text file, like the notes.
- A due time is a moment, not a time on the clock: after a flight, "nine o'clock" is nine o'clock at home.
- No repeats ("every Monday"). A calendar does that better.

## Alternatives considered

- **Windows' Task Scheduler:** rings without Jarvis, but then the list lives in two places, and a program
  that creates scheduled tasks looks like malware to a virus scanner.
