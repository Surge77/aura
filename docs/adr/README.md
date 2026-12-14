# Architecture decision records

One file per decision that took more than a minute to make. Format: context, decision,
consequences, alternatives. A decision is changed by a new ADR that supersedes the old one, never
by editing history.

| ADR | Decision | Status |
|---|---|---|
| [0001](0001-voice-model-gemini-4-live.md) | `gemini-4-live` as the voice model | accepted |
| [0002](0002-own-pipeline-not-a-framework.md) | Own asyncio pipeline, not Pipecat or LiveKit Agents | accepted |
| [0003](0003-python-uv-strict-typing.md) | Python 3.12, uv, pyright strict, 300-line files | accepted |
| [0004](0004-echo-cancellation.md) | WebRTC echo cancellation, half-duplex fallback | accepted, pending spike B |
| [0005](0005-physical-confirmation.md) | Approvals from a physical input, never speech | accepted |
| [0006](0006-on-demand-screen.md) | Screen sent only on request, one frame at a time | accepted |
| [0007](0007-session-lifetime.md) | Resumption hides the 10-minute connection limit | accepted |
| [0008](0008-port-dont-depend.md) | Port code from snipline and regin, don't depend on them | accepted |
| [0009](0009-text-in-evaluation.md) | Task suite scored text-in; voice measured separately | accepted |
| [0010](0010-hud-pyside6-qasync.md) | PySide6 HUD over a headless core via qasync | accepted |
| [0011](0011-custom-wake-word.md) | Custom-trained "hey aura" openWakeWord model | accepted |
| [0012](0012-api-key-handling.md) | Key from environment or Credential Manager | accepted |
