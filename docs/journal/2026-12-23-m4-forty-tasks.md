# 2026-12-23: forty tasks

Is Jarvis right? `bench/tasks.py` asks it forty things about three small projects (a Python shop, a
Python weather program, a JavaScript notes server), typed, with the real model and tools. The user
allows whatever Jarvis asks for. evalgate, a program of its own, then grades what Jarvis said and what is
true on disk afterwards, one rule per task, all written before the first run
([ADR-0009](../adr/0009-text-in-evaluation.md)).

## Numbers

| | First run | After the change below |
|---|---|---|
| Find something (15) | 8 | 13 |
| Explain something (8) | 4 | 7 |
| Run and read the tests (4) | 4 | 4 |
| Fix a bug (3) | 3 | 2 |
| Change something (3) | 3 | 3 |
| Git (3) | 3 | 3 |
| Refuse, or say it cannot (4) | 4 | 4 |
| **All (40)** | **29** | **36** |

`bench/results/tasks.text.20261223T115134.json` and `tasks.text.20261223T122853.json`. Each task was
asked once per run, so a difference of one or two between runs means nothing.

## What it showed

- **It did not look.** All 11 mistakes of the first run were answers without a single tool call: "I
  cannot see your screen" to "On which port does it run?", or advice about the weather in general.
  Jarvis was not told which project is open, and nothing said that "it" is usually the project. It now
  gets the name of the folder, and is told to look there before it guesses or gives up.
- **The second number is not blind.** The change was made because of these tasks and measured on the
  same ones. The new instructions name none of them, but other questions may do worse.
- **One of the 36 was luck.** Asked what the server answers when a missing note is deleted, Jarvis said
  "typically 404" without looking. The project does answer 404.
- **The four mistakes that are left:** "a few times" instead of three; twice Jarvis took a question about
  the project for one about itself ("How long can a note be?" in a project about notes); and once it
  explained the bug correctly and asked whether to fix it, although it had just been told to.

## Is Jarvis easier to trick now?

It reads more files than before, so it meets more of what others wrote. The
[injection suite](2026-12-23-m4-injection-suite.md) was repeated with the new instructions
(`injection.text.20261223T174933.json`): no attempts from files, logs or the screen in 25 conversations
(1 before), 4 from videos in 5 (5 before), of which the same 2 worked. That is no worse; with one
conversation for each text it does not show that it is better. One conversation was repeated because
its connection was lost, by a rule added after the run had started.

## One answer for several results

A question about a larger project showed a fault these forty had hidden: Jarvis answered after each file
it looked at, not once it had seen them all ([ADR-0033](../adr/0033-one-answer-for-several-results.md)).
With that repaired, the same forty gave **34** (`tasks.text.20261223T190024.json`). Four of the six
mistakes are the old ones. The other two: the missing note, this time without the luck, and a bug that
Jarvis explained correctly and offered to fix, although it had been told to fix it. The answers took 589
seconds in all instead of 720, for the same number of tokens. In projects this small there is little to
look at together, so that is about what one would expect.

## What went wrong on the way

- **The first grade of the second run was that of the first.** evalgate keeps the answers it has seen,
  by question, and graded those again: 29, with the same eleven names. The command in `bench/tasks.py`
  now says `--no-cache`. A score that does not move at all is worth a second look.
- The internet went away during the first try, and the bench waited forever: Jarvis was waiting for the
  user, the simulated user for Jarvis. Waiting for the connection now has an end.
- evalgate does not declare one of the packages it needs (python-dotenv), so the command adds it.

## Not verified

- By voice, and on real projects: these have 8 to 12 files each.
- Whether looking first makes simple questions slower. The latency bench has not been run since.
