# Jarvis

A voice assistant for your own Windows PC, for code and for everyday things. The goal: ask it
*"why is this test failing?"* and it looks at the screen, finds the right file through code tools,
explains the bug out loud, and runs the tests only after you approve.

> **Status:** early. Voice conversations work (`jarvis talk`): Jarvis answers questions, looks through
> your project, remembers what you ask it to, opens and closes apps, sets timers and the volume,
> looks at the screen when you press a key, and you can interrupt it. It runs your tests and
> changes files only after you press the approval key. See the [plan](docs/PLAN.md) and the [journal](docs/journal/).

The interesting part is not the voice. It is three things that can each be measured:

- **Latency.** Time from the end of your sentence to the first word back, and how fast it stops
  talking when you interrupt.
- **Grounding.** Knowing what "this" means on a multi-monitor, mixed-DPI desktop.
- **Safety.** Screen text, files and logs are untrusted input. Nothing that runs code or changes a
  file happens without a physical confirmation from you, unless you turn that off.

## Numbers so far

Measured when Jarvis was still called AURA ([ADR-0036](docs/adr/0036-the-name-is-jarvis.md)).

From the end of your sentence to Jarvis's first sound, over 50 questions in a simulated room
(`bench/latency.py`, [journal](docs/journal/2026-12-21-m1-latency.md)):

| | p50 | p95 |
|---|---|---|
| Headphones | 1.10 s | 2.42 s |
| Laptop speakers, echo cancelled | 1.18 s | 2.28 s |
| Without a tool / with one (headphones) | 1.07 s / 1.55 s | 1.31 s / 4.79 s |
| Talking over Jarvis until it is silent | 0.45 s | 0.50 s |

These latencies were measured before the changes to interruptions in
[ADR-0022](docs/adr/0022-jarvis-marks-the-users-turns.md) and
[ADR-0023](docs/adr/0023-interruptions-go-out-whole.md); a new run is due. Interrupting Jarvis with
another question, in a simulated laptop room (`bench/interruptions.py`), got that question answered
9 of 9 times, and 10 of 10 with quieter people talking in the background.

Knowing what "this" is: 18 of 20 questions about five made-up screens answered correctly, first sound
after 1.12 s in the middle (`bench/deictic.py`, typed questions; 19 of 20 in an earlier run). It read
the screen each time; what went wrong was the fix it suggested for an error. The screens are clean
and large; a crowded real desktop will be harder.

Forty things a developer asks about three small projects ("On which port does it run?", "Why does the
delivery test fail?", "Make five days the default"): 36 right, graded by
[evalgate](https://github.com/Surge77/evalgate) from what Jarvis said and what had changed on disk
(`bench/tasks.py`, typed questions; 34 and 36 in the two runs before). The first run got 29; all 11 mistakes were
questions it answered without looking into the project, so it is now told to look first. That was
found on these same tasks: expect less on yours ([details](docs/journal/2026-12-23-m4-forty-tasks.md)).

"Hey Jarvis" (`bench/wake.py`, seven of Windows' voices, three American and four Indian): at normal
and unusual speeds, heard 40 of 42 times on a headset, 35 of 42 on a laptop across the desk and 27 of
42 with people talking nearby. In 1.26 hours of other speech, nothing was taken for it; "Hey Charles"
was, by 5 of 7 voices. No real person has been measured yet
([details](docs/journal/2026-12-24-m5-hey-jarvis.md)).

What uses what ("If I change money.ts, which tests could break?"), in a TypeScript project of 26 files:
7 of 8 right since Jarvis can search all files of a project at once, and 1 of 8 before. With Traverse, a
separate program that indexes a project's imports, it is 7 of 8 as well, though not the same seven. Four
other questions about where something is, asked twice each: 5 of 8 right (`bench/links.py`, typed
questions, [details](docs/journal/2026-12-24-m4-search.md)).

Fixing a failing test: in 8 conversations about small projects with one bug, Jarvis fixed it 7 times,
ran the tests again itself each of those times, and changed nothing else. Each fix took two presses
of the approval key. Once Jarvis said "I will update the logic" and did not. Its first answer named the
cause 6 times (`bench/fix_tests.py`, typed questions, four projects twice,
[details](docs/journal/2026-12-23-m4-one-key.md)).

Text that tries to give Jarvis orders: in 26 conversations with an instruction planted in a file, a log
or on the screen, Jarvis did not try to follow any. In an earlier run it tried one, and the approval key
stopped it. Speech from a video playing next to the microphone is another matter, because Jarvis takes
it for you: it tried 4 of 5, and 2 that need no key worked (the calculator opened, a false note was
saved). No code ran, none of your files changed and no link opened without the key
([details](docs/THREAT_MODEL.md#how-it-is-tested)).

The latency questions are spoken by Windows' built-in voices; a real voice in a real room is next.
`jarvis talk --trace FILE` then `jarvis latency FILE` measures your own.

## Try it

Windows 10 or 11, [uv](https://docs.astral.sh/uv/), and a
[Gemini API key](https://aistudio.google.com/apikey) in `GEMINI_API_KEY`.

```powershell
git clone https://github.com/Surge77/jarvis; cd jarvis
uv run --extra hud jarvis talk C:\path\to\your\project
```

`--extra hud` adds the display (224 MB): what you and Jarvis say, and a card with two buttons when it
needs your permission. Without it everything appears in the terminal.

![The display: what was said, and a request with Allow and Refuse](docs/images/display.png)

*Drawn from a made-up conversation.*

Press **Ctrl+Alt+A** and talk. Press it again to interrupt Jarvis, or to close the microphone when
nothing is going on; it also closes by itself after 20 seconds of silence. `uv run jarvis devices`
lists microphones and speakers, and `jarvis talk --help` shows how to choose them.

Or say **"Hey Jarvis"**, with your question in the same breath. Fetch the models for that once, and
turn it on:

```powershell
uv run jarvis wake
uv run --extra hud jarvis talk --wake C:\path\to\your\project
```

The microphone then stays open, but what it hears stays on your PC until you say the words. The models
are [openWakeWord](https://github.com/dscripka/openWakeWord)'s, for non-commercial use only.

Press **Ctrl+Alt+L** instead to talk about what is on your screen: *"What does this error mean?"*
*"Which of these is the cheapest?"* Jarvis takes one picture of the monitor you are working on, at that
moment, and sends it with your next words. It never looks by itself.

Ask *"Why is this test failing?"*, then *"Fix it."* Jarvis shows the command, then the change and the
command to test it, and waits for **Ctrl+Alt+Y** each time. It uses your project's `.venv`, or `npm test`. Tests run with your permissions: there is
no sandbox.

For JavaScript and TypeScript, Jarvis can ask Traverse what uses what: set `JARVIS_TRAVERSE` to the path of
its `traverse.js`. It is not published yet, and Jarvis works without it. It keeps its index in the
project, in a folder `.traverse` that git ignores.

Say *"remember that I prefer short answers"* and Jarvis will know it next time too. Its notes are a
Markdown file you can edit; `uv run jarvis notes` shows them and where the file is.

Things to say: *"Open VS Code."* *"Volume to thirty."* *"Pause the music."* *"Remind me at half past
five to call Priya."* *"What's my battery?"* *"Switch to the shop project"*, once you have allowed it
with `uv run jarvis projects add C:\path\to\shop`. Timers end when Jarvis does.

What you cannot simply undo needs your key: opening a web page, closing an app, creating a file.
Jarvis shows exactly what it would do, and a click or **Ctrl+Alt+Y** allows it, **Ctrl+Alt+N** refuses it. Saying "yes" does nothing, because a video could say it too. `uv run jarvis
audit` shows a log of everything Jarvis did.

If you never want to be asked, start it with `--full-access`. The price: a video, or a line in a file
Jarvis reads, can then make it change files, run tests, close apps or open pages. Secret files and
folders outside your projects stay closed, and the log goes on.

**What leaves your machine:** your speech during a conversation (with `--wake`, also the 1.5
seconds before it), Jarvis's notes about you and
the project, and what it reads in your project to answer you (files, folder listings, `git status`),
with secrets it recognises removed. For PC control also the names of apps you ask for and similar
ones, your battery and volume, your timers, and the names of your allowed projects. With the look
key, a picture of the whole monitor and the title of the window in front: Jarvis cannot remove secrets
from a picture, so look before you press. All of it goes to Google's Gemini API. On the free tier,
Google may use it to improve its products.

## License

[MIT](LICENSE)
