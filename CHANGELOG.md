# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Research, plan, architecture, threat model and twelve architecture decision records.
- Package skeleton on Python 3.12 with uv, pyright strict, ruff and pytest.
- CI on Windows with SHA-pinned actions, Dependabot and dependency review.
- Spikes A, B (synthetic) and C against `gemini-4-live`, with results in `spikes/results/` and
  ADRs 0013–0017 for what they changed.
- Voice backend protocol with a strict scripted fake; policy gate, secret redaction and the
  READ tools `list_dir`, `read_file` and `git_status`.
- Gemini Live adapter (`aura.voice.gemini_live`), the only module that imports `google-genai`.
- Session package: warm connection with resumption, `goAway` and idle recycling, backoff and an
  offline state (`link`); tool calls through the gate with AURA-owned cancellation and SILENT
  results (`dispatch`); untrusted labelling; a per-minute quota meter; the turn orchestrator with
  two-stage barge-in. ADR-0018.
- Spike D: the real session stack end to end against `gemini-4-live` (tool call, resumed
  connection, audio in).
