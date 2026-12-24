# ADR-0026: A turn the server made nothing of is sent once more, whole

- **Status:** accepted
- **Date:** 2026-12-22
- **Refines:** [ADR-0022](0022-jarvis-marks-the-users-turns.md)

## Context

Jarvis sometimes heard a question, sent it, and stayed silent: 3 of 10 opening questions in one
out-loud run. The local detector had heard speech; the server returned no transcript, no answer and no
error, which it does for speech it finds too quiet. To the user that looks broken.

A fixed "I didn't catch that" from Jarvis itself would be wrong whenever the turn was a cough or
somebody else in the room.

## Decision

- **When:** 1.5 s after a turn is delivered with no transcript, no audio and no tool call. In 670 bench
  turns, 99% of those the server understood showed a sign within 0.5 s.
- **What:** the same recording is sent again as one complete turn, as interruptions are
  ([ADR-0023](0023-interruptions-go-out-whole.md)), with a note: answer it if you understand it now,
  say you did not catch it if somebody is speaking to you, say nothing if it is noise.
- **Once** per turn, never while somebody is talking, and only if the quota covers it. A new turn or
  the talk key cancels it.
- **At most two apologies in a row.** After that Jarvis stays silent until it understands something
  again: a user would have come closer by then, a room would go on for ever.

## Measured

`bench/quiet.py`: the whole voice loop in the simulated laptop room, six questions at two volumes, one
run.

| | without | with |
|---|---|---|
| 0.3 of the usual volume | 6 silent | 3 answered, 3 asked to repeat |
| 0.5 of the usual volume | 6 answered | 5 answered, 1 asked to repeat |

Answers that needed the second try started 2.0-2.4 s after the end of the turn; the others, as before.

## Rejected

- **Making the recording louder first:** no clear difference in spike K (8 of 8 against 7 of 8, and 1
  against 2 of 8 at a lower volume).
- **Sending every turn whole:** Jarvis would lose the head start of streaming on every answer.

## Consequences

- The answer to a quiet question starts about 2 s after the end of the question, not 0.5 s.
- Jarvis may say "I didn't catch that" to a noise or to people talking to each other: 2 of 4 such sounds
  in spike K's last run, 3 of 4 in an earlier one (made louder; as they are was not tried).
- The last half minute of the user's current turn is held in memory, never on disk.
- Speech too quiet for the local detector is still missed without a word.
