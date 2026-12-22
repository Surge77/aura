# AURA

A voice assistant for the developer's own machine. Ask it *"why is this test failing?"* and it
looks at the screen, finds the right file through code tools, explains the bug out loud, and runs
the tests only after you approve.

> **Status:** early. Voice conversations work (`aura talk`): AURA can look through your project and
> read files, and you can interrupt it. It cannot see the screen, run code or change files yet.
> See the [plan](docs/PLAN.md) and the [journal](docs/journal/).

The interesting part is not the voice. It is three things that can each be measured:

- **Latency.** Time from the end of your sentence to the first word back, and how fast it stops
  talking when you interrupt.
- **Grounding.** Knowing what "this" means on a multi-monitor, mixed-DPI desktop.
- **Safety.** Screen text, files and logs are untrusted input. Nothing that runs code or changes a
  file happens without a physical confirmation from you.

## Numbers so far

From the end of your sentence to AURA's first sound, over 50 questions in a simulated room
(`bench/latency.py`, [journal](docs/journal/2026-12-21-m1-latency.md)):

| | p50 | p95 |
|---|---|---|
| Headphones | 1.10 s | 2.42 s |
| Laptop speakers, echo cancelled | 1.18 s | 2.28 s |
| Without a tool / with one (headphones) | 1.07 s / 1.55 s | 1.31 s / 4.79 s |
| Talking over AURA until it is silent | 0.45 s | 0.50 s |

These latencies were measured before the changes to interruptions in
[ADR-0022](docs/adr/0022-aura-marks-the-users-turns.md) and
[ADR-0023](docs/adr/0023-interruptions-go-out-whole.md); a new run is due. Interrupting AURA with
another question, in a simulated laptop room (`bench/interruptions.py`), got that question answered
9 of 9 times, and 10 of 10 with quieter people talking in the background.

The questions are spoken by Windows' built-in voices; a real voice in a real room is next.
`aura talk --trace FILE` then `aura latency FILE` measures your own.

## Try it

Windows 10 or 11, [uv](https://docs.astral.sh/uv/), and a
[Gemini API key](https://aistudio.google.com/apikey) in `GEMINI_API_KEY`.

```powershell
git clone https://github.com/Surge77/aura; cd aura
uv run aura talk C:\path\to\your\project
```

Press **Ctrl+Alt+A** and talk. Press it again to interrupt AURA, or to close the microphone when
nothing is going on; it also closes by itself after 20 seconds of silence. `uv run aura devices`
lists microphones and speakers, and `aura talk --help` shows how to choose them.

**What leaves your machine:** your speech while the microphone is open, and what AURA reads in your
project to answer you (files, folder listings, `git status`), with secrets it recognises removed. Both go to Google's Gemini API. On
the free tier, Google may use them to improve its products.

## License

[MIT](LICENSE)
