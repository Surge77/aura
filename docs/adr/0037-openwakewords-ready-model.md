# ADR-0037: openWakeWord's ready "hey jarvis", fetched by the user, run by our own code

- **Status:** accepted; replaces the model of [ADR-0011](0011-custom-wake-word.md); two more networks since
  [ADR-0047](0047-the-name-alone.md)
- **Date:** 2026-12-24

## Context

With the name Jarvis ([ADR-0036](0036-the-name-is-jarvis.md)) there is a trained model for the wake
word: openWakeWord's, made from some 200,000 synthetic calls and 31,000 hours of other sound. Training
one as good is out of reach here. Its licence, CC BY-NC-SA 4.0, does not fit an MIT repository.

## Decision

- **`jarvis wake` fetches the three files** (3.7 MB) from openWakeWord's release, after showing the
  licence. Each must have the SHA-256 written in the code. They are never part of this repository.
- **No openwakeword package.** It would bring scipy, scikit-learn and more. What is needed of it is
  60 lines around onnxruntime, which Jarvis has already (`audio/wake.py`).
- **`jarvis talk --wake` turns it on.** Without it the microphone is closed between conversations, as
  before.
- **Nothing is sent before the word.** Then the last 1.5 seconds are sent with what follows: the
  user asks in the same breath, and the networks need a moment to be sure. That can include the end
  of what was said before the word.
- **The microphone is not reopened when the word is heard;** only the speaker is added. Opening it
  again would lose the words in between.
- **The echo canceller starts anew with every conversation.** In between, the microphone went on
  without the speaker, and one that had learnt the room lost track: in one of four simulated rooms,
  Jarvis then took its own first words for the user in 5 of 13 answers. With the key, the
  microphone is alone for a quarter of a second, and that can be enough. Until the new one has heard a second of Jarvis's voice, only speech of 0.6 s interrupts, not
  0.25 s.
- **After the name, a turn ends only after a second of quiet,** not 0.4 s, until something follows:
  people pause there, and the question was cut off and lost.
- **Jarvis tells the server that it was called.** The server often misses so short a turn. The second
  try ([ADR-0026](0026-a-second-try-for-quiet-speech.md)) then says that the wake word was heard.
- **A conversation started by voice closes after 8 quiet seconds,** not 20; an answer that is still
  pending or being spoken keeps it open, as always. If it was a mistake, the
  room is overheard for less long, and starting again by voice is easy.
- **The networks run only while somebody talks.** All the time they would cost 12 % of a core. The
  speech detector that Jarvis uses anyway decides when, and a quiet room then costs 0.3 %.
- **The threshold stays at the usual 0.5.** 0.4 heard a few more calls in our bench, and was fooled
  more often. Choosing by our own test would make the test say less.

## Consequences

- A video can say "hey Jarvis" and be listened to. It still cannot approve anything: that takes the
  key or a click, as always ([ADR-0005](0005-physical-confirmation.md)).
- Windows shows the microphone as in use all the time. A Bluetooth headset drops to telephone quality
  for as long as its microphone is open.
- Whoever sells Jarvis has to train a model of their own; ADR-0011 says how.

## Alternatives considered

- **Training our own now:** hours in Colab, for a model that would probably be worse.
- **Sending all speech and letting the model decide:** everything said in the room would go to Google.
