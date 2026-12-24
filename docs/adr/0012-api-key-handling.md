# ADR-0012: Keep the API key in the environment or Credential Manager

- **Status:** accepted
- **Date:** 2026-12-14

## Context

The Live API supports ephemeral tokens (one minute to start a session, thirty minutes to use it).
They exist so a *browser* client never holds the long-lived key. Jarvis is a desktop process on the
same machine as the key, so an ephemeral token would be minted by the same process that holds the
key, and protects nothing.

## Decision

- Read `GEMINI_API_KEY` from the environment, or from Windows Credential Manager through `keyring`
  (`jarvis config set-key` stores it there).
- Never write the key to `jarvis.toml`, logs, traces or the audit log. Config loading redacts it in
  any error message.
- `.env` files are gitignored; `.env.example` lists variable names only.

## Consequences

- Nothing secret ever enters the repository.
- If Jarvis later gains a browser-based HUD or a remote client, ephemeral tokens become the right
  tool and this ADR is superseded.
