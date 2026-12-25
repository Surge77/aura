# ADR-0017: Trigger context compression early, sized to the free tier

- **Status:** accepted
- **Date:** 2026-12-14

## Context

Two facts from research and spike A:

- Every turn is billed for its **whole history** as prompt tokens, and speech costs about
  **25–28 audio tokens per second**.
- The free tier allows **65,000 tokens per minute** for `gemini-4-live`. Sliding-window
  compression defaults to triggering at 80% of the 131,072-token window, about **105,000 tokens**.

So on the free tier, a long conversation hits the per-minute limit long before default compression
would ever run: at ~30,000 tokens of history, two turns in one minute already bill ~60,000.

## Decision

- Configure `sliding_window` compression with `trigger_tokens` around **24,000** and a target of
  about half that, so a single turn's prompt stays well under the per-minute cap.
- Make both numbers config values; on a paid tier they can rise toward the defaults.
- Record prompt token counts per turn in the trace so the effect is visible.
- **The trigger alone does not guarantee the per-minute limit.** Three quick turns at ~22,000
  tokens of history each stay under the trigger but bill ~66,000 in one minute. So Jarvis also keeps
  a quota meter: the sum of billed tokens (from `usage_metadata`) over a sliding 60 s. Above 80% of
  the limit it lowers the trigger for the rest of the session; at the limit it tells the user it
  needs a moment instead of sending a turn that would be rejected. The M1 long-session test runs
  rapid turns at high history to check both.

## Consequences

- Long sessions forget their oldest minutes sooner. The task suite and a long-session test in M1
  show whether that matters.
- Fewer prompt tokens per turn also means lower latency and cost later on a paid tier.

## Update, 24 December 2026: hold nothing back until the service refuses

Every request costs about 7,700 tokens before anything is said: some 2,000 whatever it holds, 1,700
for the instructions and the rest for the 18 tools. So the meter turned the user down after three or
four questions with a tool.

The service itself did not. On the same free key it answered 34 questions in 52 seconds, 321,000
tokens by its own count, and 26 in a second run. In two other runs the connection ended or went silent
after 3 and 10 questions; why is not known, and the network was slow that day.

So the meter counts, but refuses nothing and lowers no trigger until the service has ended a
connection with a reason that names the quota. Jarvis then says so, and from there on stays below
65,000 as before. Such a refusal has not been seen yet: the wording it looks for, "You exceeded your
current quota", is the one the service is known for.

## Update, 26 December 2026: what is left of a conversation

Instructions and tools have grown to 10,400 tokens. If they counted among the 12,000 that are kept, next to
nothing would be left of what was said. They do not count: in a typed conversation of 2,500 tokens a turn, the
prompt grew to 43,000 tokens, fell to 20,300, and Jarvis knew the last four turns, but none before
(`spikes/r_memory_left.py`, one run). So about 10,000 tokens of conversation stay, which is six minutes of
speech. The numbers stay as they are. Why the service waited for 43,000 instead of 24,000 is not known.
