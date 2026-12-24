# Security policy

## Reporting a vulnerability

Please do not open a public issue for a security problem. Use GitHub's private vulnerability
reporting on this repository (**Security → Report a vulnerability**).

Especially welcome: any way to make Jarvis run code, write a file, or send data off the machine
**without** a physical confirmation from the user, including through text on screen, file
contents, tool output, or audio.

## What Jarvis does and does not promise

See [`docs/THREAT_MODEL.md`](docs/THREAT_MODEL.md). In short: nothing that runs code or writes a
file happens without a physical confirmation, but there is no sandbox, and on the Gemini free tier
what you say and show Jarvis may be used by Google.

## Supported versions

Only the latest commit on `main` until v1.0.0.
