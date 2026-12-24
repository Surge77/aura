# ADR-0010: A PySide6 HUD over a headless core, joined with qasync

- **Status:** accepted; qasync replaced by [ADR-0035](0035-the-display-in-its-own-thread.md)
- **Date:** 2026-12-14

## Context

Milestone 5 adds a heads-up display: Jarvis's state (listening, thinking, speaking), live captions,
and the confirmation card for EXECUTE and WRITE actions. The core (session, audio, tools) is
asyncio and must stay testable without a GUI.

## Decision

- **PySide6** for the HUD and tray: frameless, always-on-top, click-through except on the
  confirmation card. snipline already uses PySide6 on this machine, including DPI handling.
- **qasync** runs the asyncio event loop on Qt's loop, so the core does not change when the HUD
  is added. The HUD subscribes to session events; it never calls tools.
- The HUD is optional at runtime: `jarvis talk` works without it (console output and hotkeys).
- **Look:** anchored in real products of this category, decided with the user at M5 with options
  side by side. Not the editorial serif / ivory / small-caps style the author has rejected before.

## Consequences

- PySide6 is LGPL; it is used as a dynamically linked library, which is compatible with MIT.
- The confirmation card on the HUD is a second physical channel (a click), alongside the hotkey.
- The HUD shows what was said on screen; that is noted in the threat model.

## Alternatives considered

- **Web UI (Tauri/Electron):** prettier tooling, but a second runtime and an IPC boundary for
  every state change.
- **Terminal UI only:** fine for development, but an assistant like the one in the films needs a
  HUD; without one it misses the point of the project.
