# ADR-0036: The name is Jarvis

- **Status:** accepted
- **Date:** 2026-12-24

## Context

Until today this project was called AURA. M5 adds a wake word, and "hey aura" is a poor one: it has
no hard consonant and sounds like "or a". The user chose Jarvis, and to use it everywhere.

## Decision

- The assistant, the package, the command (`jarvis talk`), the variables (`JARVIS_TRAVERSE`), the
  folders for notes and log, the documents and the repository are called Jarvis. There is no second
  name: nothing was released, so nobody depends on the old one.
- **Results are not rewritten.** The files in `bench/results/` and `spikes/results/` show what was
  said and measured, under the old name where it was said.

## Consequences

- openWakeWord has a ready model for "hey jarvis". Its licence, CC BY-NC-SA 4.0, forbids commercial
  use, so it cannot be part of this repository, which is MIT. It may be an optional download; its own
  page gives no measured rates, so 5.3 has to measure them either way.
- The model is told another name. All numbers from before today were measured with the old one.
- Notes and projects from before are not found by themselves: rename `%APPDATA%\aura` to `jarvis`.
- Jarvis is also the name of Marvel's assistant. A commercial product would need another one.

## Alternatives considered

- **Cosmo, Zephyr, Kairo:** less taken, but each needs a wake-word model of its own.
- **Only the wake word:** then it answers to one name and shows another.
