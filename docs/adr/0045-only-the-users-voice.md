# ADR-0045: Jarvis can learn the user's voice, and then listens to nobody else

- **Status:** accepted; the model and the limits are now those of [ADR-0048](0048-two-networks-know-the-voice.md)
- **Date:** 2026-12-26
- **Solves:** what [ADR-0023](0023-interruptions-go-out-whole.md) left open: people as loud as the user.

## Context

Whoever talks is the user, so far. With `--full-access` and a start with Windows, a video or a visitor can
open apps, change files and start Claude Code all day. And with people talking in the room, Jarvis is
interrupted at nearly every sentence.

## Decision

**`jarvis voice learn`**: the user reads eight lines aloud, Jarvis keeps 192 numbers in
`%APPDATA%\jarvis\voice.json`, and no recording. From then on it listens to nobody else.
`jarvis voice forget` undoes it. Without that file, everything is as it was.

**Speech is held back until it is known whose it is.** A voice that is clearly the user's passes after 0.4 s;
otherwise Jarvis asks again every 0.4 s with more speech, and decides when the speech ends. What was held
back then goes out whole, so nothing is lost, and what other people say never leaves the PC.

**How alike it has to be depends on how much there is.** 0.50 for 1.5 s or more, 0.25 for 0.4 s: "stop" is
too short to know better. The wake word has to reach 0.25 (0.20 since
[ADR-0047](0047-the-name-alone.md)), because the question after it is checked again.

**The same check comes before an interruption** and before the wake word opens a conversation. Somebody
else's talk does not keep a conversation open either.

**If the user is refused, they are told**, once in a conversation: Jarvis heard somebody, but not them.

**A broken file stops Jarvis at the start.** It must not obey everybody because of one.

**The model is CAM++ of [3D-Speaker](https://github.com/modelscope/3D-Speaker)** (Alibaba, Apache 2.0, 28 MB),
fetched once from the sherpa-onnx project's release and checked by its SHA-256, as for the wake word. It runs
in the onnxruntime that is there already: no new dependency.

## Consequences

- **74 people** (26 from LibriSpeech, 48 from recordings of Indian languages on OpenSLR), each the user once, in
  the simulated laptop room, compared with others of the same collection (`bench/voices.py`,
  `voices.laptop.20261226T013212.json`):

  | Speech | The user is let through | Somebody else is |
  |---|---|---|
  | 0.5 s | 90 % | 19 % |
  | 1 s | 98 % | 12 % |
  | 1.5 s | 99 % | 4 % |
  | 2 s | 100 % | 8 % |
  | 3 s | 100 % | 15 % |
  | 15 s without a break | | 20 % |

  Who talks longer is asked about more often, and gets more chances. A higher limit (0.55) halved the others in
  a trial, and refused the user 5 % of the time at 1 s instead of 2 %. Being ignored is worse, so it stays at 0.50.
- `"Hey Jarvis"` (0.7 s of any speech, in a trial of the limit): the user passes 99 %, others 25 %.
- **With four real people talking, 6 dB quieter than the user** (`bench/interruptions.py --people 6 --voices`,
  the user is one of Windows' voices, one run each):

  | | Without | With the voice |
  |---|---|---|
  | The user's new question was answered | 6 of 9 | 10 of 10 |
  | Others stopped Jarvis | 12 times | never |
  | Question to answer, in the middle | 1.1 s | 1.1 s |

  In a first run (`…-only-user.20261226T011417.json`) it was 8 of 10: Jarvis was still told that it might be other people, and twice believed it.
  Now it is told that the user said it.
- **It is a filter, not a lock.** A voice much like the user's can pass, and a recording of the user always does.
  What matters still needs the key, unless there is `--full-access`.
- Those measured were recorded in one session each. The user on another day, with a cold or across the room,
  is less like what Jarvis learned. **It has not been tried with the user of this PC.**
- The file describes a person's voice. It stays on the PC, and is not in the log or in what goes to Google.
- Starting takes 0.4 s more, and each check 13 to 27 ms of two cores, while somebody is talking.

## Alternatives considered

- **Other models**, on the same recordings without noise, at 1.5 s of speech: WeSpeaker's ResNet34-LM was as good
  (1.0 % wrong when both errors are equal), ERes2Net (1.5 %) and WeSpeaker's CAM++ (2.0 %) were not.
- **Comparing with other people's voices as well** (score normalisation): worse here, with 74 people.
- **Sending all speech and dropping the answer:** faster by nothing, and it sends other people to Google.
- **Learning on, from every turn:** a wrong turn would teach it the wrong voice.
