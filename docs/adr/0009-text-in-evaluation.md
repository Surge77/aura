# ADR-0009: Score the task suite with text input, measure voice separately

- **Status:** accepted
- **Date:** 2026-12-14

## Context

Jarvis needs two different kinds of numbers:

- **Is it right?** Did it find the bug, call the right tools, refuse what it should refuse?
- **Is it fast and does it feel live?** Latency, barge-in stop time, wake-word accuracy.

Answering "is it right?" through a microphone means recording 40 questions, replaying them
exactly, and transcribing the answers. That adds noise that has nothing to do with correctness.

## Decision

- The **task suite** (M4, 40 developer tasks on fixture repositories) drives the same session,
  model, tools and policy with **text input** (`send_client_content`). Answers are the model's
  output transcription; what changed on disk, how the tests end and which tools ran is written below
  it. evalgate grades both with one rule per task. Its LLM judge was not needed: every task has an
  answer that a rule can recognise.
- **Voice numbers** come from separate benches with recorded audio: latency over 50 utterances,
  barge-in on headphones and speakers, wake word over an hour of background audio.
- Jarvis exposes an evalgate target (`bench/tasks.py`, `answer`). evalgate stays outside Jarvis's code, so the
  thing being graded cannot influence its grade.

## Consequences

- The task suite is repeatable and cheap to rerun after every prompt or tool change.
- A spoken-input bug (mishearing) would not show up in the task suite. The voice benches cover the
  audio path, and a small set of spoken versions of suite tasks can be added if mishearing becomes
  a real problem.
