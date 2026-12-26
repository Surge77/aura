# 2026-12-25 and 26: everything on the list

The user asked what was missing, and then for all of it. Nine pull requests, each on top of the one before.

## What came of it

| | |
|---|---|
| #29 | "Close Chrome" could close another app. Now only the one that is meant |
| #30 | Options are remembered, and Jarvis starts with Windows ([ADR-0039](../adr/0039-started-by-windows.md)) |
| #31 | Tabs, windows, typing, files, lock and sleep ([ADR-0040](../adr/0040-more-of-the-pc.md)) |
| #32 | "What does this error mean?" works by voice alone ([ADR-0041](../adr/0041-jarvis-looks-by-itself.md)) |
| #33 | Reminders outlive a restart and reach a year ahead ([ADR-0042](../adr/0042-reminders-that-last.md)) |
| #34 | News, prices and the weather ([ADR-0043](../adr/0043-answers-from-the-web.md)) |
| #35 | Big coding tasks go to Claude Code ([ADR-0044](../adr/0044-big-tasks-go-to-claude-code.md)) |
| #36 | Jarvis can learn the user's voice, and then listens to nobody else ([ADR-0045](../adr/0045-only-the-users-voice.md)) |
| #37 | A lost headset no longer leaves it deaf ([ADR-0046](../adr/0046-audio-devices-come-and-go.md)) |

## What the measurements showed

- **The user's voice decides more than loudness.** With four people reading aloud in the room, they stopped
  Jarvis 12 times in 9 questions; once it knew the user's voice, never in 10.
- **Jarvis was told two things at once.** The check had passed the user's voice, and the note to the model still
  said that it might be somebody else. Twice in ten it believed the note. Now the note says what is known.
- **The town went missing.** Asked about a second town, Jarvis gave the first one's temperature. Every line of the
  forecast names the town now.
- **A worry that was none.** Instructions and tools have grown to 10,400 tokens, and compression keeps 12,000. It
  turned out that the service does not count the first among the second
  ([ADR-0017](../adr/0017-compression-sized-for-free-tier.md)).
- **The new echo canceller is the old one.** livekit 1.4.0 returned the same 40 seconds bit for bit as 1.3.0.

## What went wrong on the way

- **The first limits for the voice let one in five others through.** They came from single tries; Jarvis asks
  again every 0.4 s, and each time is another chance.
- **A check called a right answer wrong.** "Do the same for division" was spelled out for Claude Code instead of
  marked as a follow-up. Both are fine.
- **Comparing with a crowd of other voices** is meant to make the check better. With 74 people it got worse.

## Not tried

A real person's voice, unplugging a headset, locking and sleep, and a login with the start switched on.
