# ADR-0008: Port code from sibling repos instead of depending on them

- **Status:** accepted
- **Date:** 2026-12-14

## Context

Two of the author's earlier projects already solved parts of Jarvis:

- **snipline:** screen capture, Per-Monitor-DPI-Aware-V2, monitor geometry with typed
  physical/logical rectangles, and a `RegisterHotKey` wrapper with clear failure messages.
- **regin:** an allow/deny/ask permission gate with a deny-all default, a Tool protocol and
  registry, and an MCP adapter with an "ask" floor.

Depending on them as packages would pull snipline's PySide6 GUI into Jarvis's headless core, and
regin's internals are not a public API.

## Decision

Copy the specific modules into Jarvis, adapted, with a header comment naming the source repository,
path and commit hash. Ported code keeps (or gains) its tests.

| Source | Commit | Into |
|---|---|---|
| `snipline/src/snipline/platform/{dpi,geometry,monitors}.py`, `capture/{service,mss_backend,frame}.py` | `719de88` | `jarvis/platform/`, `jarvis/context/screen.py` |
| `snipline/src/snipline/platform/hotkey.py` | `719de88` | `jarvis/platform/hotkey.py`, re-hosted on a Win32 message thread instead of Qt |
| `regin/src/regin/permissions.py`, `tools/{base,mcp}.py` | `a06160a` | `jarvis/policy.py`, `jarvis/tools/` |

## Consequences

- Jarvis stays a single installable package with no GUI dependency in its core.
- Fixes do not flow back automatically; the header comment makes divergence easy to trace.
- evalgate is different: it is *used*, not copied, because it grades Jarvis from the outside and
  must not share code with what it grades.
