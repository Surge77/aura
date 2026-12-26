# Architecture

How the pieces fit and why they are shaped this way. For what is built when, see
[`PLAN.md`](PLAN.md); for the reasoning behind each choice, the [ADRs](adr/).

## Layering

Dependencies point down only. Nothing in a lower layer imports from a higher one.

```
                         app shell
            jarvis.cli, jarvis.talk · jarvis.app (the display)
                              │
                    session orchestrator
       jarvis.session — state machine, reconnects, turns, interruptions
                              │
   ┌──────────┬───────────┬───┴────────┬────────────┬─────────────┐
 voice      audio      tools + gate   context     audit + trace
backend      io        policy/confirm  look key   
   └──────────┴───────────┴────────────┴────────────┴─────────────┘
                              │
                       jarvis.platform (Win32)
          ctypes, DPI awareness, monitors, hotkey message thread
```

The rule that keeps it testable: **only `jarvis.platform` calls Win32**, and **only
`jarvis.voice.gemini_live` imports `google-genai`**. Everything else runs headless in tests against
fakes.

## One spoken turn

```
hotkey (Win32 thread) ──▶ session: idle → listening
mic callback (PortAudio thread) ─▶ AEC (10 ms frames) ─▶ VAD (32 ms windows)
                                     onset ─▶ new turn: activity_start, the last 0.3 s, then
                                              the speech (ADR-0019, ADR-0022);
                                           or over Jarvis: duck, and hold the speech; confirmed
                                              as the user's: flush, and send it whole once it is
                                              over (ADR-0023); if not: volume back, drop it
                                     end of speech ─▶ voice.end_turn() = activity_end (ADR-0022)
server: tool_call(read_file, …) ─▶ gate.admit() ─▶ [confirm.ask() if it needs the key] ─▶ tool.run()
                               ◀─ send_tool_response(result, labelled untrusted)
server: audio chunks (24 kHz) ─▶ playback queue ─▶ speaker  (also fed to AEC as the reverse stream)
server: interrupted ─▶ playback.flush(); pending tool calls cancelled (after a confirmed barge-in
        or the talk key: the server's own voice detection is off)
server: turn_complete, and the last word played ─▶ session: speaking → idle
```

### Latency spans

`jarvis talk --trace FILE` and the bench write one JSON line per event (`jarvis.trace`), marked by
wrappers around the backend, the observer, the detector's side of the session and the speaker's
render callback. `jarvis latency FILE` (`jarvis.latency`) turns them into these spans
([ADR-0021](adr/0021-how-latency-is-measured.md)):

| Span | From | To |
|---|---|---|
| `to_first_audio` | last voiced sample | first audio chunk received |
| **`to_first_sound`** | **last voiced sample** | **first block handed to the speaker** |
| `barge_in_to_silent` | user voice onset during playback | Jarvis leaves the speaking state (confirmed barge-in) |

`to_first_sound` is the headline number, because it is what the user waits through (the device's
own output latency, about 25 ms, comes on top). The last voiced sample is known in the bench; in a
live run it is estimated as the detector's end of turn minus its 0.4 s of silence. A trace holds
times, states and tool names, never words.

## Threads and the event loop

| Thread | Owns | Talks to the loop by |
|---|---|---|
| asyncio (the main one if there is no display) | session, voice backend, tools, policy, audit | — |
| PortAudio input / output callbacks | raw frames | `loop.call_soon_threadsafe` into bounded queues |
| Win32 hotkey thread | `RegisterHotKey` + its message pump | `loop.call_soon_threadsafe` |
| Qt, always the main one | captions, card and tray, if installed | `loop.call_soon_threadsafe`; gets each `View` as a Qt signal ([ADR-0035](adr/0035-the-display-in-its-own-thread.md)) |

Audio callbacks never block and never allocate large buffers. A full queue drops the oldest frame
and counts the drop in the trace, so overload is visible instead of silent.

## The policy gate

Every tool declares a capability class:

| Class | Examples | Default |
|---|---|---|
| READ | `list_dir`, `read_file`, `search_project`, `git_status`, `code_links` | allow, inside the project root, minus the sensitive-path deny list |
| EXECUTE | run tests, change a file and run its tests, close an app, hand a task to Claude Code | ask |
| WRITE | change a file, create a file | ask |
| CONTROL | `open_app`, `sound`, `set_timer`, `switch_project`: what the user can undo | allow, but ask if the model has read untrusted data since the user last spoke, or if the tool asks for it ([ADR-0028](adr/0028-controlling-the-pc.md)) |
| NOTES | `remember`, `forget` | allow, unless the model has read untrusted data since the user last spoke ([ADR-0025](adr/0025-memory.md)) |
| SCREEN | `look_at_screen`: one picture of the screen, for the model | ask |
| LOOKUP | `search_web`, `weather`: a few words for one service that is fixed in the code | allow, but ask if the model has read untrusted data since the user last spoke ([ADR-0043](adr/0043-answers-from-the-web.md)) |
| NETWORK | data to an address the model names: `open_link` | ask |

The user's look key takes a picture too, without the gate: `session/sight.py` sends it right before
their next words. Either way, until their next question the model counts as having read untrusted
data ([ADR-0029](adr/0029-the-look-key.md), [ADR-0041](adr/0041-jarvis-looks-by-itself.md)).

"Ask" means `jarvis.confirm` shows the exact arguments (or the diff) and waits for a **physical**
approval: the approval key, or a click on the card. Voice cannot approve
([ADR-0005](adr/0005-physical-confirmation.md)). No answer within the timeout is a refusal. A
refusal is returned to the model as a normal tool result, so it can explain instead of retrying.

At most one request is open at a time. A press approves only the one that was on the screen when the
key went down, and only after 0.7 s; once a request is withdrawn (talk key, a newer request, lost
connection, timeout), a late press approves nothing. Speech neither approves nor withdraws one
([ADR-0027](adr/0027-the-approval-key-and-the-log.md)). `gate.py` puts policy, key and log together:
an approval is on the disk before the action runs, or the action does not run.

`read_file` returns a file in pieces of about 2,000 tokens, or 40 lines around a text it looked for:
what a tool returns stays in the conversation, and the oldest part of that is dropped past 24k tokens
(ADR-0017). `search_project` looks through all files and has the same room for its answer
([ADR-0034](adr/0034-searching-the-whole-project.md)).

READ results pass a secret scanner (key-shaped strings, private-key blocks) that redacts before
the result is sent, because reading a file means sending it to Google.

Tool results that contain screen, file or process output are wrapped and labelled as untrusted
data before they go back to the model. The label is a mitigation, not a defence: the defence is
that the gate, not the model, decides what runs.

## Session lifecycle

```
connect(config with compression + resumption)
  │  sessionResumptionUpdate(handle) ─▶ keep latest resumable handle
  │  goAway(timeLeft) ─▶ finish the current turn, reconnect with the handle
  │  socket closed unexpectedly ─▶ reconnect with the handle, back off on repeated failure
  └─ idle for 100 s ─▶ close cleanly (the server closes at 120 s without warning)
                       ─▶ open a fresh connection at once, resuming with the handle (ADR-0014)
     hotkey pressed while (re)connecting ─▶ mic audio buffered locally (up to 15 s),
                       flushed in order once connected; the turn is marked "cold" in the trace
```

The user should never hear a reconnect. If one happens mid-sentence, the trace records it.

## Module map

```
src/jarvis/
  cli.py                the `jarvis` command and its options
  commands.py           what every command but `talk` does
  saved.py              the options `jarvis talk --save` remembers
  windowless.py         `jarvis talk` started by Windows, without a terminal
  talk.py               builds the real thing: devices, hotkeys, session, Gemini
  console.py            what `jarvis talk` prints, requests for the key included
  toolbox.py            all tools, and what they work on: project, notes, timers, PC
  conversation.py       what the talk key means; one queue for keys and frames
  prompt.py             the system instruction sent on every connection
  session/
    orchestrator.py     turns and states, barge-in, quota decisions
    ports.py            states, and the Speaker and Observer protocols
    link.py             warm connection: resumption, goAway, idle recycle, backoff
    ducking.py          volume down on a possible barge-in, back up if it was nothing
    interruption.py     what was said over Jarvis, sent whole with a note on what was heard
    second_try.py       a turn the server made nothing of, sent once more, whole
    recap.py            what was said lately, for a connection that cannot have the history
    activity.py         whether a turn is in progress, so the link knows when to reconnect
    events.py           link states, settings and boundary events
    buffer.py           input kept in order while no connection is ready
    dispatch.py         tool calls through the gate; cancellation and SILENT results
    answer.py           what the model gets for one call: a result, or a result and a picture
    batch.py            the calls of one turn of the model: one answer for all their results
    untrusted.py        labels tool output as data
    quota.py            tokens billed per sliding minute
    budget.py           whether the quota covers another turn, and what to do if not
    settings.py         the session's tunable numbers
  voice/
    base.py             VoiceBackend protocol + event types
    gemini_live.py      the only google-genai import
    fake.py             scripted server events for tests
  audio/
    devices.py          device selection and streams; the only sounddevice import
    following.py        other devices when these are gone, or not Windows' default any more
    echo.py             echo canceller, half-duplex fallback; the only livekit import
    playback.py         output queue: duck, flush, and what the canceller must remove
    vad.py              speech detector (Silero) and the onset / end-of-speech rules
    loudness.py         the user's voice or a quieter one in the room, by level
    ears.py             microphone frames in, the user's speech out to the session
    wake.py             "Jarvis", from openWakeWord's networks and two more
    voiceprint.py       speech to 448 numbers that are alike for the same person, with two networks
    whose.py            is it the user who is talking? decided as early as it can be
    model_files.py      fetches the models that are not in this repository, once
    standby.py          the microphone between conversations: waits for the wake word
    models/             the vendored Silero model
  tools/
    base.py             Tool protocol, registry, capability classes
    fs.py, git.py       READ tools
    tests.py            run_tests (EXECUTE)
    find_tests.py       is there a test with that name?
    edit.py             edit_file (WRITE)
    edit_and_test.py    edit_and_test (EXECUTE): both, for one press of the key
    structure.py        code_links (READ): what uses what, from Traverse if the user has it
    environment.py      what the programs Jarvis starts get to see of its environment
    notes.py            NOTES tools: remember, forget
    claude_code.py      ask_claude_code (EXECUTE), claude_code_status (CONTROL)
    web.py              NETWORK tool: open_link
    search_web.py       search_web (LOOKUP), with Tavily
    weather.py          weather (LOOKUP), with Open-Meteo
    apps.py             open_app (CONTROL) and close_app (EXECUTE)
    window.py           which window is meant; window (CONTROL): front, minimize, maximize
    tab.py              tab (CONTROL): the tabs of a browser
    type_text.py        type_text (EXECUTE): types where the cursor is
    open_file.py        open_file (CONTROL): folders, documents and media
    rest.py             rest (CONTROL): lock and sleep; without limits also shut down, restart
    command.py          run_command (SYSTEM): only without limits, as the next two
    delete.py           delete_files (SYSTEM): into the Recycle Bin
    hands.py            click, press_keys, scroll (SYSTEM)
    browse.py           use_browser (SYSTEM), browser_task (CONTROL): tasks on websites
    never.py            what is refused even then
    look.py             look_at_screen (SCREEN)
    repeat.py           what the model asks for twice in a row is done once
    pc.py               pc_status (READ) and sound (CONTROL)
    timer.py            set_timer, cancel_timer (CONTROL)
    project.py          switch_project (CONTROL)
    create.py           create_file (WRITE)
  browser/              tasks in the user's Chrome: errand.py (one task, step by step), steps.py
                        (what a step can be), thinker.py (the model that chooses), reading.py (when
                        a page is ready), chrome.py (the Playwright server), setup.py (`jarvis browser`), start.py
  mcp.py                a small client for one MCP server on this PC
  my_voice.py           the user's voice in a small file; learn_voice.py makes it, `jarvis voice learn`
  claude_code.py        one task at a time for Claude Code, and what it reports
  race.py               asks the next service if one is slow
  online.py             the one place that asks web services something
  files.py              writes Jarvis's own small files, whole or not at all
  tokens.py             roughly how many tokens a text costs
  notes.py              what Jarvis remembers between runs, in a Markdown file the user can edit
  pc.py                 the PC as the tools see it: a protocol, so tests use a stand-in
  names.py              finds what was said out loud among written names
  timers.py             timers that follow the clock, and the file they are kept in
  projects.py           the folders the user allows Jarvis to switch between
  policy.py             allow / ask / deny decisions
  gate.py               every tool call: policy, then the key, then the log
  second_look.py        a second model judges what follows something untrusted, without limits
  greeting.py           what `jarvis talk` prints at the start
  confirm.py            the one open request and what a key press does to it
  look.py               one picture of the screen, checked, logged and labelled
  audit.py              hash-chained append-only JSONL
  trace.py              timing events as JSON lines, from wrappers around the seams
  latency.py            per-turn and barge-in spans, percentiles
  platform/             Win32 only: hotkey.py, keys.py, screen.py (a picture), processes.py,
                        shell.py; windows_pc.py does pc.py with start_menu.py,
                        top_windows.py, arrange.py, keyboard.py, sound.py, power.py, rest.py
                        alarm.py, recycle.py, mouse.py and elements.py (what a window has, by
                        name; com.py calls it); admin.py (administrator rights); startup.py (with
                        Windows, and the Start menu), single.py (one Jarvis at a time) and
                        dialog.py (a message, without a terminal)
  app/                  the display: view.py (what is shown, without Qt), shell.py (the two
                        threads), hud.py (what, when, where), captions.py, card.py, tray.py,
                        panel.py and look.py (drawing), start.py
```

`bench/` (beside `src/`, not in the package): `latency.py` and `interruptions.py`, on the shared
`rig.py` with its simulated `room.py` or the real one (`mouth.py`), and `make_utterances.py`;
`deictic.py`, questions about the pictures `make_screens.py` renders; `fix_tests.py`, small projects
with a bug to explain and fix; `injection.py`, what the planted texts of `injections.py` achieve;
`tasks.py`, the forty questions of `tasks.jsonl` about the projects in `repos/`, graded by evalgate;
`wake.py`, whether "Jarvis" is heard, and what else is taken for it.
