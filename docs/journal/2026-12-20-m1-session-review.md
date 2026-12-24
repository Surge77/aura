# 2026-12-20 — M1 part 2: review fixes

PR #5's review raised 12 findings. All 12 held up against the code and are fixed, each with a test
(except the two in the spike script, which were checked by re-running it).

| Where | What was wrong | Now |
|---|---|---|
| `dispatch` | Cancelling a tool task before its first step skips its cleanup, so a call abandoned the moment it arrived stayed pending for good and blocked idle recycling | A run that has not started is flagged, not cancelled, and answers `SILENT` as usual |
| `gemini_live` | `turn_complete` with `interaction_status: IN_PROGRESS` counted as the end of the turn | Same rule as the SDK: the status decides when present |
| `link` | A finished question with no reply yet looked idle, so `goAway` closed the connection at once | The owed answer keeps it busy, for 10 s at most (noise is never answered) |
| `link` | A caption arriving after `turn_complete` made the link look busy for good | Captions do not count as generation |
| `orchestrator` | Speaking (instead of pressing the key) got past the quota limit | Both go through one admission check |
| `orchestrator` | A barge-in confirmed after the user had finished left the state on "listening" | It goes to "thinking" |
| `orchestrator` | A drop right after the talk key left the next answer muted | Muting ends with the connection |
| `quota` | A request larger than the whole limit was told to wait 60 s, for ever | It is reported as never affordable, and the session starts a new conversation |
| `buffer` | Returning an unsent chunk could exceed the audio cap | Trimmed on return too |
| spike D | A truncated answer, a different model or an earlier reconnect could pass | Each is checked |

A second review of those fixes raised four more, all valid and fixed with tests:

- An error result from an untrusted tool skipped the untrusted-data label.
- A fresh start requested while a connection was being resumed was forgotten. Reconnect requests
  made during a connect now survive it.
- After refusing an outgrown conversation, a quick second press was let through on the old
  connection. The history now counts until a new conversation is actually connected.
- When both confirmations of a barge-in arrived, the second one reopened a finished turn.

Found while fixing these: the talk key did nothing about Jarvis's voice when the quota refused the
turn. It now always silences Jarvis first. Pressing it also cuts off an answer that is still being
generated but has not reached the speaker, and restores a ducked volume.

`interaction_status` was probed live first: `gemini-4-live` sends none today, with or without a
tool call pending, so that fix changes nothing until Google starts sending it.

Spike D was re-run on the fixed stack
(`spikes/results/d_session_smoke.default.20261220T174721.json`): all three turns pass. Audio turn,
end of turn → first reply audio: 981 ms (412 ms on 2026-12-17). Two single runs; the bench in
part 3 is what will give a distribution.

Gate: ruff, pyright strict 0 errors, **209 passed, 3 skipped**.
