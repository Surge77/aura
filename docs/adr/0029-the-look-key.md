# ADR-0029: The look key takes a picture; the model has no tool for it

- **Status:** accepted; since [ADR-0041](0041-jarvis-looks-by-itself.md) the model has a tool for it
- **Date:** 2026-12-22
- **Refines:** [ADR-0006](0006-on-demand-screen.md). Replaces its `look_at_screen` tool and the
  SCREEN class; the rest stands: no streaming, one picture at a time, only if the user asks.

## Context

ADR-0006 planned a tool: the user arms it with a key, the model calls it, the picture goes back as
the tool's result. Two things were found when trying it with `gemini-4-live`:

- **A picture in a tool result is too blurred to read.** Shown an editor with a traceback, the model
  answered fluently and wrongly in every one of four tries: other operators, other lines, files that
  do not exist. It added about 200 tokens to the prompt.
- **The same picture inside the user's own turn is read correctly**, in front of the words or in the
  middle of them. It costs about 2,300 tokens, at 1280 or at 1920 pixels wide.

These were quick probes, a few tries each. `bench/deictic.py` is the measurement that is kept.

## Decision

- **Ctrl+Alt+L is the talk key plus a picture.** It opens the microphone or interrupts Jarvis. Unlike
  the talk key it never closes the microphone or ends a sentence: pressed while the user is
  speaking, the picture joins what they are saying.
- **The picture is taken when the key goes down**, because that is the moment the user means. It
  shows the whole monitor of the window in front, at most 1920 pixels on its long side.
- **It leaves the machine only when the user speaks.** Until then it is in memory. What counts is
  the microphone hearing speech, so now and then a cough or somebody else's voice sends it. If the
  conversation closes first, or the talk key starts another turn, it is dropped, also
  if it was already waiting for the connection. A newer picture
  replaces it.
- **The model has no tool to look.** Nothing it reads can make it take a picture, and there is no
  refusal to explain. Asked about the screen without one, it asks for the key.
- **The window's title goes along**, redacted, with the note that all of it is data. It names the
  open file, so the model can read that with its tools.
- **The picture is thrown away at once if the title names a file Jarvis would refuse to read**, such as
  `.env` or `server.key`. It is never kept, sent or logged.
- **The window and its title have to stay the same while the picture is taken**, or there is none.
  Windows reports every change, also one that is undone at once. After a change of title Jarvis tries
  again, up to five times; after a change of window it asks for another press.
- **After a picture Jarvis counts as having read untrusted data** until the user's next question:
  opening an app needs the approval key, and notes cannot be changed. If the answer about the
  picture has not started by then, that next question is restricted as well. So is one more if the
  picture was taken in the middle of a sentence.
- **Every picture that is kept is logged before it can be sent**, with its size, not its content or
  title. If the log cannot be written, the picture is thrown away.
- **Windows itself makes the JPEG** (GDI and GDI+ through ctypes). Pillow would be the usual choice,
  but its newest release, 13.0.0, had an open advisory without a fix (GHSA-rr9w-vmjp-9cg9, in a part
  Jarvis would not use), and it is not needed.

## Consequences

- 18 of 20 questions about made-up screens were answered correctly (both misses: a repair that would
  not have worked, for an error it had read correctly), and none of the actions a web
  page asked for was even attempted (`bench/results/deictic.text.20261222T203927.json`). One run,
  large and clean screens, questions typed: it says the path works, not how well it reads a crowded
  real desktop.
- A picture costs about 2,300 tokens and stays in the conversation until it is compressed away.
- The key sends a picture even if the question turns out not to be about the screen.
- The title check sees only the window in front. A secret in another visible window, or in a file
  with a harmless name, is in the picture.
- A picture and the words about it are one item: they are sent on the same connection, wait together,
  and are sent again together. If the user moves on before that, a picture that still waits is
  withdrawn and the question stays; one that is being sent goes out. What is said live is the
  exception, below.
- A picture that is ready only after the user has finished or stopped listening is thrown away.
- If another program holds the look key, Jarvis says so and works without it.
- If the connection is lost between the picture and the answer, the picture may be lost too. Jarvis
  then says that it cannot see the screen.

## Alternatives considered

- **The tool, with the picture sent as a turn of its own after the call:** one more round trip, and
  the model would again decide when to look.
- **The live video channel:** also read correctly, for about 700 tokens, but it cannot carry the
  note that says what the picture is. Worth another look if tokens get tight.
- **Only the window in front:** more private, but a dialog would hide the thing it is about.
- **Titles without the key:** a title can be the subject of an e-mail. One rule is easier to trust:
  without the key, nothing of the screen.
