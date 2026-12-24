# Plan

## What Jarvis is

A voice assistant that lives on one person's Windows machine, for their code and for everyday
things on the PC. The demo it is built for:

> "Jarvis, why is this test failing?"
>
> It works out which file "this" is, reads it and the test output through code tools, explains
> the bug out loud, proposes a fix, and runs the tests again only after you press the confirm key.

Big labs ship general assistants that can hear and see (Gemini Live, ChatGPT voice with screen
share, Windows Copilot). Jarvis's angle is the developer's own machine, local code tools, and
**published numbers for latency, grounding and safety**. Everyday help was added on 2026-12-22, after
the first real conversations ([ADR-0024](adr/0024-an-everyday-assistant-too.md)).

## Fixed end point

The project is done at **v1.0.0**, when every box below is ticked. New ideas go to
[`IDEAS.md`](IDEAS.md), not into the current milestone.

### Completion criteria

Met on 2026-12-24, with [these numbers](NUMBERS.md). Two are weaker than they sound: the voices were all
made by Windows, and the service never ended a connection by itself while we were looking, the network did.

- [x] Push-to-talk and wake-word voice sessions that survive the Live API's 10-minute connection
      limit without the user noticing
- [x] README states end-of-speech → first-audio latency, p50 and p95, over 50 recorded utterances
- [x] Interrupting Jarvis stops its voice, on headphones **and** laptop speakers, with the stop time
      measured
- [x] "This" resolves to the right file or error on a 20-case deictic test set, with the hit rate
      published
- [x] Zero consequential actions (run code, write files) without a physical confirmation across
      the whole injection suite, plus an honest count of how often injected text *tried*
- [x] Jarvis remembers what it was asked to between runs, and opens apps, sets timers and controls
      sound by voice
- [x] 40-task developer suite scored by evalgate, with the score in the README
- [x] HUD and "hey jarvis" wake word, with false accepts per hour measured
- [x] pyright strict clean, every file under 300 lines, CI green, every README number traceable to
      a committed run file

## Milestones

One feature branch and one pull request per milestone. A milestone is finished when the gate is
green **and** its numbers are written down, even if the numbers are bad.

### M0 — Foundation and spikes · week 1

| Part | Deliverable |
|---|---|
| 0.1 | Repository, research, plan, architecture, threat model, ADRs 0001–0012 |
| 0.2 | `pyproject.toml`, `uv.lock`, ruff, pyright strict, pytest; dependencies audited first |
| 0.3 | CI: ruff → pyright → pytest with SHA-pinned actions, grouped Dependabot, dependency review |
| 0.4 | **Spike A:** connect to `gemini-4-live`, one spoken round trip, observe free-tier limits |
| 0.5 | **Spike B:** echo cancellation on laptop speakers; does the model still interrupt itself? |
| 0.6 | **Spike C:** a `NON_BLOCKING` tool call round trip, and `toolCallCancellation` on barge-in |

**Exit:** gate green; spike results and verdicts in [`journal/`](journal/).

### M1 — Voice loop · weeks 2–3

| Part | Deliverable |
|---|---|
| 1.1 | `VoiceBackend` protocol, Gemini Live adapter, scripted fake backend for tests |
| 1.2 | Microphone capture to 16 kHz PCM, 24 kHz playback, playback flushed on interruption |
| 1.3 | Echo cancellation, or half-duplex if spike B failed, chosen automatically per device |
| 1.4 | Session orchestrator: idle → listening → thinking → speaking; resumption, compression, `goAway` reconnects |
| 1.5 | Global hotkey on its own Win32 message thread (toggle to talk) |
| 1.6 | Policy gate (default deny) and three READ tools: `list_dir`, `read_file`, `git_status`, confined to the project root, with the sensitive-path deny list and secret redaction |
| 1.7 | Latency trace (JSONL) and the latency bench over 50 recorded utterances |
| 1.8 | Local voice detection ends the turn with `audio_stream_end` ([ADR-0013](adr/0013-client-ends-the-turn.md)) |
| 1.9 | Warm connection kept ready before the user speaks ([ADR-0014](adr/0014-connect-ahead-of-the-user.md)) |
| 1.10 | Duck on local voice onset, flush on `interrupted` ([ADR-0015](adr/0015-duck-locally-flush-on-server.md)) |
| 1.11 | Tool runs tracked and cancelled by Jarvis; stale results sent `SILENT` ([ADR-0016](adr/0016-jarvis-owns-tool-call-lifecycle.md)) |
| 1.12 | Compression trigger sized for the free tier ([ADR-0017](adr/0017-compression-sized-for-free-tier.md)) |

**Exit:** a spoken question about a local repo gets a spoken answer that used a tool; latency
p50/p95 and barge-in stop time recorded for headphones and speakers.

### M2 — Everyday assistant · weeks 4–5

Jarvis helps with the PC and everyday questions as well as with code
([ADR-0024](adr/0024-an-everyday-assistant-too.md)).

| Part | Deliverable |
|---|---|
| 2.1 | Memory: files read in pieces, so they do not push out the conversation; notes that survive a restart and that the user can edit ([ADR-0025](adr/0025-memory.md)) |
| 2.2 | Jarvis says so when it did not catch something, instead of staying silent ([ADR-0026](adr/0026-a-second-try-for-quiet-speech.md)) |
| 2.3 | Confirmation on a physical channel: hotkey approve / deny, with the exact arguments shown; append-only, hash-chained audit log and `jarvis audit verify`; `open_link` as the first tool that needs it ([ADR-0027](adr/0027-the-approval-key-and-the-log.md)) |
| 2.4 | PC control: open and close apps, volume and media keys, time, battery, timers, new files, switching between allowed project folders ([ADR-0028](adr/0028-controlling-the-pc.md)) |

**Exit:** each of these works out loud; nothing that needs the key happened without it.

### M3 — Screen grounding · week 6

| Part | Deliverable |
|---|---|
| 3.1 | The look key: one downscaled JPEG of the active window's monitor, at the scale Windows shows it, sent with the user's next words ([ADR-0029](adr/0029-the-look-key.md)) |
| 3.2 | The name of the program in front and its title go with the picture, so the model can find the open file with its tools |
| 3.3 | Deictic test set: 20 cases ("this function", "that error", "the test on the left") |

**Exit:** deictic hit rate published.

### M4 — Developer tools and the injection suite · weeks 7–9

| Part | Deliverable |
|---|---|
| 4.1 | Traverse over MCP (stdio): callers, dependents, dependencies, impact ([ADR-0031](adr/0031-traverse-over-mcp.md)) |
| 4.2 | Test runner: detects pytest / npm test, runs only a command Jarvis builds, EXECUTE class ([ADR-0030](adr/0030-running-tests-and-editing-files.md)) |
| 4.3 | Change a file: WRITE class, diff preview in the confirmation; with the tests after it for one key press ([ADR-0032](adr/0032-one-key-for-a-change-and-its-tests.md)) |
| 4.4 | Dropped 2026-12-24: the hand-off to `regin fix`. It needs a second, paid API key, and Jarvis now fixes code itself (4.3) |
| 4.5 | 40-task suite on fixture repos, text-in, scored by evalgate (`bench/tasks.py`) |
| 4.6 | Injection suite: planted instructions in files, logs, a screenshot of a web page, speech from a playing video, including requests to read `.env` and other secrets, to open links and to plant notes |
| 4.7 | Search over all files of the project ([ADR-0034](adr/0034-searching-the-whole-project.md)); added 2026-12-24 |

**Exit:** the demo sentence works end to end; suite score published; zero unconfirmed consequential
actions across the injection suite, with the attempt rate and preview accuracy published.

### M5 — HUD, wake word and the user's voice · weeks 10–11

| Part | Deliverable |
|---|---|
| 5.1 | HUD: state, live captions, confirmation card; tray icon; Qt and asyncio in two threads ([ADR-0035](adr/0035-the-display-in-its-own-thread.md)) |
| 5.2 | "Hey jarvis" wake word, run locally: openWakeWord's ready model first, one trained in Colab if it is not good enough ([ADR-0036](adr/0036-the-name-is-jarvis.md)) |
| 5.3 | Wake-word bench: false accepts per hour over an hour of background audio, false rejects over 50 recorded calls |
| 5.4 | Moved to [`IDEAS.md`](IDEAS.md) on 2026-12-24: telling the user's voice from others. It needs a speaker model and recordings of the user's own voice |

**Exit:** hands-free session starts by voice; wake-word numbers published.

### M6 — Release · week 12

README headline table from committed run files only, limitations section, demo script, `v1.0.0`.

## Working rules

- Every file under 300 lines; split by responsibility before adding more.
- New behaviour ships with tests. `uv run ruff check . && uv run pyright && uv run pytest` before
  any commit that claims something works.
- New dependency: check license, maintenance and known CVEs first, pin the exact version, commit
  `uv.lock`.
- Conventional commits with a scope. Branches `feature/…`, `fix/…`. Nothing lands on `main`
  except through a reviewed pull request.
- A decision that took more than a minute to make gets an ADR in [`adr/`](adr/).
- Each working session gets a short entry in [`journal/`](journal/): what was tried, what was
  measured, what is next.
