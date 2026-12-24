# Contributing

Jarvis is a solo project with a fixed end point ([`docs/PLAN.md`](docs/PLAN.md)). Issues and ideas
are welcome; ideas that are not in v1 go to [`docs/IDEAS.md`](docs/IDEAS.md).

## Setup

Windows 10 or 11, and [uv](https://docs.astral.sh/uv/).

```sh
uv sync --all-extras        # Python 3.12 + dev tools, from uv.lock
uv run jarvis talk            # in a project folder: Ctrl+Alt+A, then talk
```

Set the Gemini key in your environment (never in a file inside the repo):

```powershell
$env:GEMINI_API_KEY = "..."
```

## The gate

Every commit that claims something works passes this first:

```sh
uv run ruff check .
uv run ruff format --check .
uv run pyright
uv run pytest
```

CI runs the same steps on Windows.

## Rules

- Every file under 300 lines. Split by responsibility before adding more.
- New behaviour ships with tests. Tests never call the real Gemini API; they use the scripted fake
  backend.
- Only `jarvis/platform/` calls Win32. One module each imports `google-genai`
  (`jarvis/voice/gemini_live.py`), `livekit` (`jarvis/audio/echo.py`) and `sounddevice`
  (`jarvis/audio/devices.py`).
- New dependency: check its license, maintenance and known vulnerabilities first, pin the exact
  version, and commit `uv.lock`.
- Conventional commits with a scope, for example `feat(audio): flush playback on interruption`.
- Branches: `feature/…`, `fix/…`. Changes reach `main` only through a pull request.
- A decision that took more than a minute gets an ADR in [`docs/adr/`](docs/adr/).
- Numbers in the README come from committed run files, never from memory.

## Privacy

Never commit voice recordings, screenshots, audit logs or traces from your own machine. The
`.gitignore` keeps the usual locations out; check `git status` before every commit anyway.
