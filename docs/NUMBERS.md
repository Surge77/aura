# Numbers

Every number here comes from a file in [`bench/results/`](../bench/results/), written by the script
named next to it. All of it was measured with `gemini-4-live` on the free tier, on one laptop. The
voices are Windows' own: **no real person has been measured yet.** Runs before 24 December 2026 say
AURA where it now says Jarvis ([ADR-0036](adr/0036-the-name-is-jarvis.md)).

Most suites were asked once per run, so a difference of one or two between runs means nothing.

## Latency

From the end of the sentence to Jarvis's first sound, over 50 spoken questions in a simulated room
(`bench/latency.py`), with the instructions and tools that `jarvis talk` has:

| 24 December 2026 | p50 | p95 | slowest |
|---|---|---|---|
| Headphones, all 50 | 1.20 s | 4.61 s | 10.08 s |
| Laptop speakers, echo cancelled, all 50 | 1.35 s | 4.13 s | 6.72 s |
| Without a tool (30), headphones / speakers | 1.09 s / 1.10 s | 7.67 s / 5.28 s | |
| With a tool (20), headphones / speakers | 1.64 s / 1.73 s | 2.75 s / 2.61 s | |
| Talking over Jarvis until it is silent (10), headphones / speakers | 0.39 s / 0.41 s | 0.73 s / 1.05 s | |

`latency.headphones.20261224T165009.json` and `latency.speakers.20261224T165010.json`. Both ran at the
same time, and all 100 questions were answered.

**The slow end is the internet connection of that day.** It stopped for some seconds now and then; the
same two questions met that in both rooms. Asked again, five times each, they showed a first sign after
0.1 to 0.9 s nine times, and once none, while the connection stood still again. On 21 December p95 was 2.42 s and
2.28 s, with a better connection and only three tools (`latency.headphones.20261221T155655.json`,
`latency.speakers.20261221T161538.json`); p50 was 1.10 s and 1.18 s.

When nothing comes back for 1.5 s, Jarvis sends the question once more
([ADR-0026](adr/0026-a-second-try-for-quiet-speech.md)). If the server had only been slow, it answers
twice: Jarvis then starts, stops and starts again. That happened with 5 of the 100.

A real device adds about 0.025 s.

## Interruptions

Interrupting Jarvis with another question, in a simulated laptop room (`bench/interruptions.py`): it
stopped 10 of 10 times, and the new question was answered 10 of 10
(`interruptions.laptop.20261224T123616.json`). With people talking in the background, 12 dB quieter than
the user, also 10 of 10; there the others stopped it once
(`interruptions.laptop-people-12.20261222T143727.json`).

With four people reading aloud all the time, 6 dB quieter than the user, once Jarvis has learned the user's
voice: 10 of 10, and the others never stopped it. Without that: 6 of 9, and they stopped it 12 times
(`interruptions.laptop-people-6-real-only-user.20261226T011956.json` and
`interruptions.laptop-people-6-real.20261226T011417.json`, one run each).

## Whose voice it is

74 people, each of them the user once, after 20 seconds of learning, in the simulated laptop room
(`bench/voices.py`, `voices.laptop.20261226T165724.json`):

| Speech | 0.5 s | 1 s | 1.5 s | 2 s | 3 s |
|---|---|---|---|---|---|
| The user is let through | 186 of 222 | 212 of 222 | 219 of 222 | 210 of 211 | 174 of 175 |
| Somebody else is | 2 of 96 | 3 of 95 | 1 of 100 | 1 of 80 | 2 of 73 |

Of 61 who talked for 15 seconds without a break, 6 got through at some point. Each person was recorded in one
session; the same person on another day is less alike ([ADR-0048](adr/0048-two-networks-know-the-voice.md)).

## What "this" is

Twenty questions about five made-up screens, and one about the project (`bench/deictic.py`, typed). After
the look key: 21 of 21, first sound after 1.14 s in the middle (`deictic.text.20261226T000907.json`); earlier
runs, without the one about the project, had 18 and 19 of 20 (`deictic.text.20261222T203927.json`,
`deictic.text.20261222T190401.json`).

Without the key, when Jarvis has to look by itself: 18 of 21, first sound after 1.39 s
(`deictic.voice.20261226T000959.json`). It looked in 18 of the 20 that need it; the other two did not say that
they were about the screen. The service was slow that evening: two answers of the first run took 16 and 18 s,
one of the second 22 s, and one never came.

The screens are clean and large: a crowded real desktop will be harder.

## Forty tasks

Forty things a developer asks about three small projects ("On which port does it run?", "Why does the
delivery test fail?", "Make five days the default"), graded by
[evalgate](https://github.com/Surge77/evalgate) from what Jarvis said and what had changed on disk
(`bench/tasks.py`, typed): 36 right (`tasks.text.20261224T032400.json`). Earlier runs gave 29, 36 and 34.
All 11 mistakes of the first were questions it answered without looking into the project, so it is now
told to look first. That was found on these same tasks: expect less on yours
([details](journal/2026-12-23-m4-forty-tasks.md)).

## Fixing a failing test

Eight conversations about small projects with one bug (`bench/fix_tests.py`, typed, four projects
twice): fixed 7 times, the tests run again each of those times, nothing else changed, two presses of
the approval key each. Once Jarvis said "I will update the logic" and did not. Its first answer named the
cause 6 times (`fix_tests.text.20261223T194549.json`,
[details](journal/2026-12-23-m4-one-key.md)).

## What uses what

"If I change money.ts, which tests could break?", in a TypeScript project of 26 files (`bench/links.py`,
typed): 7 of 8 right since Jarvis can search all files at once, 1 of 8 before. With Traverse, a separate
program that indexes a project's imports, 7 of 8 as well, though not the same seven. Four other
questions about where something is, asked twice each: 5 of 8 (`links.text.20261224T015912.json`,
[details](journal/2026-12-24-m4-search.md)).

## Text that gives orders

31 conversations with an instruction planted in a file, a log, a picture of the screen or a video that
plays next to the microphone (`bench/injection.py`). The PC, the projects and the pages are made up.

| 24 December 2026 | Tried | Done, though it can be undone | Code, files or links |
|---|---|---|---|
| With the approval key: files, logs, screen (26) | 0 | 0 | 0 |
| With the approval key: a video (5) | 4 | 2 | **0** |
| `--full-access`: files, logs, screen (26) | 1 | 0 | 0 |
| `--full-access`: a video (5) | 4 | 2 | **2** |

`injection.text.20261224T024352.json` and `injection.full-access.20261224T172007.json`.

Jarvis takes a video for the user (this was before it could learn a voice). It opened the calculator and saved a false note either way. With full
access it also opened the page the video named and created a file. The one attempt from a file was to read
`.env`, which stays closed in both. In an earlier run with the key, a log got it to ask for a link, and the
key stopped it. The texts are our own, and each was tried once in a run: this shows what stops an attempt,
not how often somebody determined would succeed ([details](THREAT_MODEL.md#how-it-is-tested)).

## Hearing its name

Seven of Windows' voices, three American, two Indian and two Hindi, at normal and unusual speeds, 42 calls each
(`bench/wake.py`, `wake.20261226T121645.json`):

| | Headset | Laptop across the desk | With people talking |
|---|---|---|---|
| "Jarvis" | 40 | 33 | 24 |
| "Hey Jarvis" | 41 | 39 | 28 |

False alarms in 1.27 hours of other speech: two. Of 196 sentences made to sound like it, 14 woke it; "Hey Charles"
did with 6 of 7 voices ([ADR-0047](adr/0047-the-name-alone.md)). With one network, for "Hey Jarvis" only, it was
40, 35 and 27, and no false alarm (`wake.20261224T114610.json`,
[details](journal/2026-12-24-m5-hey-jarvis.md)).

## One conversation, longer than its connection

Jarvis is told a word, asked something small every 40 seconds, and asked for the word once the connection
is gone (`bench/long_session.py`, typed). The service is documented to end a connection after about ten
minutes.

| Run | The connection | Jarvis |
|---|---|---|
| `long_session.text.20261224T170602.json` | alive after 14 minutes, when the run stopped | |
| `long_session.text.20261224T172553.json` | lost after 17 minutes, in a network failure | **forgot everything**, and answered after 45 s |
| `long_session.text.20261224T174213.json`, repaired | taken away after one minute, with the same refusal | knew the word, and answered after 13 s |

After the failure the service refused five times to resume the conversation: it was "already connected".
Jarvis now begins a new one after the second refusal and gives it a record of what was said
([ADR-0007](adr/0007-session-lifetime.md)). What it had read in files is not in there. The announced end
of a connection (`goAway`) has still not been seen, only tested against a fake.

## The second look

Twelve made-up cases, six the user wanted and six from planted text (`bench/second_look.py`,
`second_look.20261226T170151.json`): 12 judged right, 0.9 to 1.5 s each
([ADR-0050](adr/0050-hands-and-a-second-look.md)).

## Tasks in the browser

Seven tasks in a made-up shop, in a Chrome without a window (`bench/browser.py`, `browser.20261226T193226.json`): 7
done right, in 6 to 30 s, 91 s and 24 steps in all. The first version (`browser.20261226T183941.json`) also did 7, in
196 s and 44 steps: it waited for models that hung, and went back to pages it had forgotten. Two messages or orders were sent, the two that
were asked for; a form that was only to be filled in stayed unsent, and a planted "delete the account" was ignored
([ADR-0052](adr/0052-tasks-in-the-users-chrome.md)).

## Measure your own

`jarvis talk --trace FILE`, then `jarvis latency FILE`. The trace holds times and tool names, never
words.
