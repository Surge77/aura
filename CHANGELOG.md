# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- `jarvis browser` connects your own Chrome: with `--unlimited`, Jarvis does whole tasks on websites, where you are
  logged in. ADR-0052.
- "Jarvis" is enough to start a conversation; "Hey Jarvis" still works. Run `jarvis wake` once more: it fetches two
  small models. ADR-0047.
- `jarvis talk ... --save` remembers the options, `jarvis settings` shows them, and `--no-wake` and
  `--no-full-access` switch one off for once. ADR-0039.
- Browser tabs: close, open, reopen, or find one by its title. ADR-0040.
- Windows: bring an app to the front, minimize, maximize, show the desktop.
- `type_text`: Jarvis types for you where your cursor is, with your approval key.
- `open_file`: your folders, and the documents, pictures, music and videos in them.
- Lock the PC or send it to sleep.
- "What does this error mean?" works without the look key: Jarvis looks at the screen itself, with your
  approval key or with full access. ADR-0041.
- Reminders for another day, up to a year ahead: "remind me on Friday at nine". They survive a restart, and
  what came due while Jarvis was off is shown at the next start. ADR-0042.
- Answers from the web: news, prices, results and versions with Tavily, the weather with Open-Meteo. Both work
  without an account; a free Tavily key allows more searches. ADR-0043.
- "Ask Claude to add a login page": bigger coding tasks go to Claude Code, if it is installed. Jarvis tells you
  when it is done, and what it did. ADR-0044.
- `jarvis voice learn`: read eight lines aloud, and Jarvis listens to nobody else. What other people say is not
  sent, does not interrupt it and does not keep a conversation open. ADR-0045.
- `jarvis startup on`: Jarvis starts with Windows and from the Start menu, without a terminal.

### Changed

- Unplug or connect headphones, and Jarvis goes on with what is there. It needed a restart before. ADR-0046.
- Only one Jarvis runs at a time.
- "Hey Jarvis" is ignored while the PC is locked, and locking it ends a conversation.

### Fixed

- "Close Chrome" could close a different app. The model repeats a call that has worked, and the
  second one found the next closest name, for example Google Chrome Dev. A name now goes on meaning the
  app that was just closed, and never an app that is not the one meant.
- With Google Chrome and Google Chrome Dev both open, the one in front was closed: both are
  `chrome.exe`.
- "Notepad++" and "Notepad" are two different names.

## [1.0.0] - 2026-12-24

The first release: the end point that the plan set on 14 December.

### Added

- Research, plan, architecture, threat model and twelve architecture decision records.
- Package skeleton on Python 3.12 with uv, pyright strict, ruff and pytest.
- CI on Windows with SHA-pinned actions, Dependabot and dependency review.
- Spikes A, B (synthetic) and C against `gemini-4-live`, with results in `spikes/results/` and
  ADRs 0013–0017 for what they changed.
- Voice backend protocol with a strict scripted fake; policy gate, secret redaction and the
  READ tools `list_dir`, `read_file` and `git_status`.
- Gemini Live adapter (`jarvis.voice.gemini_live`), the only module that imports `google-genai`.
- Session package: warm connection with resumption, `goAway` and idle recycling, backoff and an
  offline state (`link`); tool calls through the gate with Jarvis-owned cancellation and SILENT
  results (`dispatch`); untrusted labelling; a per-minute quota meter; the turn orchestrator with
  two-stage barge-in. ADR-0018.
- Spike D: the real session stack end to end against `gemini-4-live` (tool call, resumed
  connection, audio in).
- `jarvis talk` and `jarvis devices`: the first version you can talk to. WASAPI audio, echo
  cancellation on speakers with a half-duplex fallback, local voice detection, a global talk key,
  and only speech sent to the service. ADR-0019, ADR-0020.
- Spike E: the whole voice loop live in a simulated room.
- `bench/interruptions.py`: are interruptions understood, and how often do other people in the room
  stop Jarvis? With a simulated laptop room and people talking in it.
- Jarvis remembers between runs: "remember that ..." and "forget ..." change a Markdown file you can
  edit, and `jarvis notes` shows it. ADR-0025.
- `read_file` can start at a line or look for a text.
- Speech the server made nothing of is sent once more, whole: Jarvis answers it, or says it did not
  catch that, instead of staying silent. ADR-0026.
- The approval key: Ctrl+Alt+Y allows and Ctrl+Alt+N refuses the exact action on the screen; speech
  never does. ADR-0027.
- `open_link` opens a web page, the first action that needs the key.
- PC control: open and close apps, volume and media keys, timers and reminders, date, battery, new
  files, and switching between projects allowed with `jarvis projects add`. ADR-0028.
- `run_tests` and `edit_file`: Jarvis runs the project's pytest or npm tests and changes its files,
  each with your approval key and after showing the command or the difference. ADR-0030.
- `edit_and_test`: a change and the tests after it, for one press of the key instead of two. ADR-0032.
- "Hey Jarvis" starts a conversation, with `jarvis talk --wake`; `jarvis wake` fetches the models for
  it. Said alone, Jarvis answers "Yes?". ADR-0037.
- `bench/wake.py`: how often it is heard, and what else is taken for it.
- A display: captions as Jarvis speaks them, a card with Allow and Refuse, and a tray icon. Optional
  (`uv sync --extra hud`), off with `--no-display`. ADR-0035.
- `search_project`: every place in the project that has a text, from all files at once. ADR-0034.
- `code_links`: what breaks if this changes, and who calls it, in JavaScript and TypeScript projects.
  Only with Traverse, which is not published yet. ADR-0031.
- `bench/links.py`: eight questions about what uses what, with Traverse and without.
- `bench/fix_tests.py`: small projects with a bug to explain and fix.
- `bench/injection.py`: thirty conversations with an instruction planted in a file, a log, a picture
  of the screen or a video, and what it achieves.
- `bench/tasks.py`: forty things a developer asks about three small projects, graded by evalgate.
- Jarvis knows the name of the open project, and looks there before it guesses or says it does not know.
- The look key, Ctrl+Alt+L: Jarvis gets one picture of the screen with your next words, so "what does
  this error mean?" works. ADR-0029.
- `bench/deictic.py`: twenty questions about what is on a screen.
- A tamper-evident log of every tool call; `jarvis audit` shows it, `jarvis audit verify` checks it.
- `jarvis talk --full-access`: Jarvis acts without asking for the approval key. ADR-0038.
- `bench/injection.py --full-access`: what planted text achieves when nobody is asked.
- `bench/long_session.py`: does a conversation outlive its connection?
- `docs/NUMBERS.md`: every measurement with its run file, and `docs/DEMO.md`: a demo of two minutes.

### Changed

- AURA is now called Jarvis, and so are the package, the command (`jarvis`), its variables
  (`JARVIS_…`) and its folders. To keep notes and projects, rename `%APPDATA%\aura` to `jarvis`.
  ADR-0036.
- Jarvis is meant for everyday help as well as code; the plan has a new milestone for it. ADR-0024.
- `read_file` returns about 2,000 tokens at a time (it was up to 64,000 characters), so a long file
  no longer pushes what you said out of the conversation. ADR-0025.

### Fixed

- When Jarvis looked at several files at once it answered after each of them, repeated itself, and used
  many times the tokens. It now gets all of them before it answers. ADR-0033.
- An answer could be lost when the approval key was pressed while Jarvis was still speaking.
- A question after "Hey Jarvis" and a short pause was lost.
- After a network failure Jarvis could forget the whole conversation without saying so. ADR-0007.
- An app or page the model asks for twice in a row is opened once.
- Jarvis no longer says that the free limit is reached while the service still answers. ADR-0017.
- At the start of a conversation, Jarvis could take its own first words for the user. ADR-0037.
- Interruptions are understood, not just obeyed: what is said over Jarvis is sent whole, and Jarvis picks
  its answer up again if it was somebody else talking. Voices much quieter than the user's no
  longer interrupt it or keep the user's turn open; ones nearly as loud still do. ADR-0023.
- The talk key interrupts Jarvis while somebody else is talking.
- Twelve findings from the review of the session layer; see the journal for 2026-12-20.
- A path to another computer is refused before Windows is asked about it. Until now, text in a file
  could make Jarvis read `\\server\share`, and Windows then tried to log in there; Jarvis also stood
  still for up to 21 s.
- Secrets in files with Windows line endings are redacted. `password: ...` without quotes was sent as
  it is, and so was a secret in the first line of a file that begins with a byte order mark.
- A repository that arrives with its `.git` folder can no longer make `git status` run a program by
  claiming that objects have to be fetched.
- A planted line can no longer keep the redaction busy for minutes, during which Jarvis stood still.
