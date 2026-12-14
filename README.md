# AURA

A voice assistant for the developer's own machine. Ask it *"why is this test failing?"* and it
looks at the screen, finds the right file through code tools, explains the bug out loud, and runs
the tests only after you approve.

> **Status:** planning. Nothing runs yet. The build plan, research and design decisions land in
> the first pull request.

The interesting part is not the voice. It is three things that can each be measured:

- **Latency.** Time from the end of your sentence to the first word back, and how fast it stops
  talking when you interrupt.
- **Grounding.** Knowing what "this" means on a multi-monitor, mixed-DPI desktop.
- **Safety.** Screen text, files and logs are untrusted input. Nothing that runs code or changes a
  file happens without a physical confirmation from you.

## License

[MIT](LICENSE)
