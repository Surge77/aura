# Jarvis

A voice assistant for your own Windows PC, for code and for everyday things. The goal: ask it
*"why is this test failing?"* and it looks at the screen, finds the right file through code tools,
explains the bug out loud, and runs the tests only after you approve.

Jarvis answers questions, from the web too, looks through your project, runs its tests and fixes them,
remembers what you ask it to, opens and closes apps, sets timers and the volume, and looks at the screen when
you ask or press a key. You can interrupt it at any time. Version 1.0 is the end point its [plan](docs/PLAN.md) set; the
[journal](docs/journal/) says how it got there.

![The display: what was said, and a request with Allow and Refuse](docs/images/display.png)

*Drawn from a made-up conversation.*

The interesting part is not the voice. It is three things that can each be measured:

- **Latency.** Time from the end of your sentence to the first word back, and how fast it stops
  talking when you interrupt.
- **Grounding.** Knowing what "this" means: on the screen, and in your project.
- **Safety.** Screen text, files and logs are untrusted input. Nothing that runs code or changes a
  file happens without a physical confirmation from you, unless you turn that off.

## Numbers

| | |
|---|---|
| First sound after your question, over 50 spoken ones | 1.20 s in the middle on headphones, 1.35 s on speakers; p95 4.6 s and 4.1 s, on a bad connection |
| Talking over Jarvis until it is silent | 0.4 s in the middle |
| Knows what "this" on the screen is | 21 of 21 with the look key, 18 of 21 without |
| Forty developer tasks on small projects | 36 right |
| Fixes a failing test | 7 of 8 |
| Code run, files changed or links opened by planted text, without your key | 0 in 31 conversations |
| The same with `--full-access` | 2 in 31, both by a video next to the microphone |
| Once it knows your voice, lets you through | 603 of 608 turns of 1.5 s or more; and 4 of 253 by other people |
| Hears "Jarvis" | 40 of 42 on a headset, 33 of 42 on a laptop, 24 of 42 with people talking; "Hey Jarvis" 41, 39 and 28 |
| Wakes by mistake | twice in 1.27 hours of speech, and "Hey Charles" does it |

It was spoken by Windows' built-in voices or typed, and the voices are recordings of 74 people; nobody has been
measured while using it. What
was asked, what went wrong and the run files: [docs/NUMBERS.md](docs/NUMBERS.md).

## Limits

- **Everything it hears and reads in a conversation goes to Google** (see
  [below](#what-leaves-your-machine)).
- **It can be wrong, and sound sure.** About one answer in ten in the tests above was. The card
  shows every change before it is made: read it.
- **It takes any voice for yours until you teach it yours** (`jarvis voice learn`), and even then a similar one
  can pass. What runs code, changes files or opens a page still needs your key, unless you start it with
  `--full-access`.
- **There is no sandbox.** Tests you allow run with your permissions.
- **Its name is harder to hear with an accent or in a noisy room.** "Hey Jarvis" is heard more often than
  "Jarvis", and the talk key always works.
- **Talking about it calls it.** "Jarvis is slow today" starts a conversation.
- **It cannot** send messages, delete files, or run programs other than your tests and Claude Code. It runs
  on Windows only, and needs the internet.

What it protects, from whom, and what it does not: the [threat model](docs/THREAT_MODEL.md).

## Try it

Windows 10 or 11, [uv](https://docs.astral.sh/uv/), and a
[Gemini API key](https://aistudio.google.com/apikey) in `GEMINI_API_KEY`.

```powershell
git clone https://github.com/Surge77/jarvis; cd jarvis
uv run --extra hud jarvis talk C:\path\to\your\project
```

`--extra hud` adds the display (224 MB): what you and Jarvis say, and a card with two buttons when it
needs your permission. Without it everything appears in the terminal.

Press **Ctrl+Alt+A** and talk. Press it again to interrupt Jarvis, or to close the microphone when
nothing is going on; it also closes by itself after 20 seconds of silence. `uv run jarvis devices`
lists microphones and speakers, and `jarvis talk --help` shows how to choose them.

Or say **"Jarvis"** and your question; a short pause between them is fine. Fetch the models for that
once, and turn it on:

```powershell
uv run jarvis wake
uv run --extra hud jarvis talk --wake C:\path\to\your\project
```

The microphone then stays open, but what it hears stays on your PC until you say the name. Three of the
models are [openWakeWord](https://github.com/dscripka/openWakeWord)'s, for non-commercial use only; two are from the
[Home Assistant community](https://github.com/fwartner/home-assistant-wakewords-collection).

To have it listen to **nobody but you**, close Jarvis and read eight lines aloud. It takes a minute, fetches two
models once (55 MB), and keeps 448 numbers about your voice on your PC, no recording:

```powershell
uv run jarvis voice learn
```

To type all that only once, add `--save`: from then on `jarvis talk` is enough, and `jarvis settings` shows
what it means. Then Windows can start Jarvis for you, without a terminal:

```powershell
uv run --extra hud jarvis talk --wake C:\path\to\your\project --save
uv run jarvis startup on
```

It is also in the Start menu then. Its ring in the tray, next to the clock, shows that it is running and
quits it; `jarvis startup off` undoes this.

Ask about what is on your screen: *"What does this error mean?"* *"Which of these is the cheapest?"* Jarvis
takes one picture of the monitor you are working on and sends it to Google, after your approval key, or at once
with `--full-access`. It says so on its display each time. For what is only there for a moment, press
**Ctrl+Alt+L** instead: that takes the picture right then, and sends it with your next words.

Ask *"Why is this test failing?"*, then *"Fix it."* Jarvis shows the command, then the change and the
command to test it, and waits for **Ctrl+Alt+Y** each time. It uses your project's `.venv`, or `npm test`. Tests run with your permissions: there is
no sandbox.

For JavaScript and TypeScript, Jarvis can ask Traverse what uses what: set `JARVIS_TRAVERSE` to the path of
its `traverse.js`. It is not published yet, and Jarvis works without it. It keeps its index in the
project, in a folder `.traverse` that git ignores.

Say *"remember that I prefer short answers"* and Jarvis will know it next time too. Its notes are a
Markdown file you can edit; `uv run jarvis notes` shows them and where the file is.

Things to say: *"Open VS Code."* *"Volume to thirty."* *"Pause the music."* *"Remind me on Friday at half past
five to call Priya."* *"What's my battery?"* *"Close the YouTube tab."* *"Switch to VS Code."* *"Open my
resume, it's in my documents."* *"Type: thank you, see you on Monday."* *"Lock the PC."* *"Switch to the shop
project"*, once you have allowed it with `uv run jarvis projects add C:\path\to\shop`.

*"Will it rain in Pune tomorrow?"* *"Who won the match?"* *"What's the newest version of Python?"* Jarvis
looks these up. Searching works without an account, but only now and then; a free key from
[Tavily](https://app.tavily.com) in `TAVILY_API_KEY` allows 1,000 searches a month.

*"Ask Claude to add a dark mode."* If you have [Claude Code](https://code.claude.com), Jarvis hands it the big
tasks, in the project that is open. It changes files and runs tests, on your Claude plan, but does not commit or
delete anything. A notification tells you when it is done.

Reminders are kept when Jarvis closes: what came due meanwhile is shown at the next start.

What you cannot simply undo needs your key: opening a web page, closing an app, typing, creating a file.
Jarvis shows exactly what it would do, and a click or **Ctrl+Alt+Y** allows it, **Ctrl+Alt+N** refuses it.
Saying "yes" does nothing, because a video could say it too. `uv run jarvis audit` shows a log of
everything Jarvis did.

If you never want to be asked, start it with `--full-access`. The price: a video, or a line in a file
Jarvis reads, can then make it change files, run tests, close apps or open pages. Secret files and
folders outside your projects stay closed, and the log goes on.

`--unlimited` goes further: any command, files anywhere, clicks and keys in any app, deleting (into the Recycle
Bin), shutting down, and Claude Code without its own limits. Jarvis never asks and leaves no step to you. It
starts only after `jarvis voice learn`, and **whoever it takes for you can do anything on your PC**. A second
model stops what seems to come from a page or a file instead of you, but it can be wrong
([what stays closed](docs/adr/0049-without-limits.md)). For administrator rights too:
`uv run jarvis startup on --admin`; Windows asks you once.

*"Find me the cheapest train to Mumbai on Friday."* *"Open my last order and tell me when it comes."* With
`--unlimited`, Jarvis works through websites **in your own Chrome, where you are logged in**, in a tab group of its
own, while you go on talking or working. Install [Node.js](https://nodejs.org) first. This then fetches Microsoft's
Playwright server and leads you through adding its extension to Chrome:

```powershell
uv run jarvis browser
```

What stands on the pages goes to Google, and Jarvis can send, order and delete in your accounts. It does so only if
you said it, as far as a second model can tell ([how](docs/adr/0052-tasks-in-the-users-chrome.md)). CAPTCHAs and codes
from your phone stop it. With Claude Code and Claude's own Chrome extension, *"ask Claude to do it in the browser"*
works as well.

To show it to somebody: a [demo script](docs/DEMO.md) of two minutes, with a project that has a bug.

## What leaves your machine

Your speech during a conversation (with `--wake`, also the 1.5 seconds before it), Jarvis's notes about
you and the project (from the start, before anybody speaks), and what it reads in your project to answer you (files, folder listings, `git
status`), with secrets it recognises removed. For PC control also the names of apps you ask for and similar
ones, names of files close to one you ask for, your battery and volume, your timers, and the names of your allowed projects. With the look
key, a picture of the whole monitor and the title of the window in front: Jarvis cannot remove secrets
from a picture, so look before you press. All of it goes to Google's Gemini API. On the free tier,
Google may use it to improve its products.

When Jarvis searches the web, the words it searches for go to Tavily, which may keep them and use them to
train models; you see them each time. When you ask for the weather, the name of the place goes to
[Open-Meteo](https://open-meteo.com). A task for Claude Code, and the files it reads, go to Anthropic.

## License

[MIT](LICENSE)
