# ADR-0011: Train a custom "hey aura" wake word for openWakeWord

- **Status:** replaced by [ADR-0037](0037-openwakewords-ready-model.md): the project was called AURA then
- **Date:** 2026-12-14

## Context

Hands-free start needs a wake word detected locally, continuously, on CPU. openWakeWord runs small
ONNX models and is Apache-2.0, but its **pretrained** models are CC BY-NC-SA, which does not fit an
MIT project. None of them say "aura" anyway.

## Decision

- Runtime: openWakeWord (ONNX Runtime, CPU), always local; no audio leaves the machine until the
  wake word fires.
- Model: a custom **"hey aura"** model trained with openWakeWord's Colab notebook (or the
  community `openwakeword-train` pipeline): synthetic positive clips plus negatives recorded on this
  machine's microphone.
- The trained model and its training config are committed, with how it was made documented.
- Push-to-talk stays available; the wake word is an addition, not a replacement.

## Consequences

- Numbers to publish: false accepts per hour over an hour of background audio (music, video,
  typing, talking), and false rejects over 50 recorded "hey aura" calls by the author.
- A model trained mostly on synthetic voices may miss real accents; real-mic negatives and a few
  real positives reduce that, and the false-reject rate will show it.
- While Jarvis is speaking, the detector ignores input (its own voice must not wake it).
