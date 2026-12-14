# ADR-0003: Python 3.11, uv, pyright strict, 300-line files

- **Status:** accepted
- **Date:** 2026-12-14

## Context

Everything AURA reuses is Python: snipline (capture, DPI, hotkey), regin (permissions, tools, MCP),
and evalgate (scoring). The Live API's Python SDK is first-party. The machine's interpreter is
Python 3.11.

## Decision

- Python **3.11**, asyncio throughout.
- **uv** for environments, with `uv.lock` committed and every dependency pinned to an exact version.
- **pyright strict**, **ruff**, **pytest** (with `pytest-asyncio`).
- Every file under **300 lines**; split by responsibility before adding more.
- Every new dependency is checked for license, maintenance and known CVEs before it is added.

## Consequences

- Same tooling as the sibling repos, so ported code keeps its tests and types.
- Real-time audio in Python is fine when the callbacks only move bytes into queues; the heavy work
  (echo cancellation, VAD) runs in native code (WebRTC APM, ONNX Runtime).
- The 300-line rule forces the session orchestrator to stay a state machine, not a god object.

## Alternatives considered

- **TypeScript / Node:** matches Traverse, but would mean rewriting the capture and permission code.
- **Rust:** best for audio latency, worst for iteration speed and reuse.
