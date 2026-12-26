# Architecture decision records

One file per decision that took more than a minute to make. Format: context, decision,
consequences, alternatives. A decision is changed by a new ADR that supersedes the old one, never
by editing history.

| ADR | Decision | Status |
|---|---|---|
| [0001](0001-voice-model-gemini-4-live.md) | `gemini-4-live` as the voice model | accepted |
| [0002](0002-own-pipeline-not-a-framework.md) | Own asyncio pipeline, not Pipecat or LiveKit Agents | accepted |
| [0003](0003-python-uv-strict-typing.md) | Python 3.12, uv, pyright strict, 300-line files | accepted |
| [0004](0004-echo-cancellation.md) | WebRTC echo cancellation, half-duplex fallback | accepted; live speaker test pending |
| [0005](0005-physical-confirmation.md) | Approvals from a physical input, never speech | accepted |
| [0006](0006-on-demand-screen.md) | Screen sent only on request, one frame at a time | accepted, the tool superseded by 0029 |
| [0007](0007-session-lifetime.md) | Resumption hides the 10-minute connection limit | accepted |
| [0008](0008-port-dont-depend.md) | Port code from snipline and regin, don't depend on them | accepted |
| [0009](0009-text-in-evaluation.md) | Task suite scored text-in; voice measured separately | accepted |
| [0010](0010-hud-pyside6-qasync.md) | PySide6 HUD over a headless core via qasync | accepted |
| [0011](0011-custom-wake-word.md) | Custom-trained "hey aura" openWakeWord model | replaced by 0037 |
| [0012](0012-api-key-handling.md) | Key from environment or Credential Manager | accepted |
| [0013](0013-client-ends-the-turn.md) | The client decides end of speech (`audio_stream_end`) | accepted, signal superseded by 0022 |
| [0014](0014-connect-ahead-of-the-user.md) | Connect before the user speaks | accepted |
| [0015](0015-duck-locally-flush-on-server.md) | Duck on local voice onset, flush on server `interrupted` | accepted, flush superseded by 0022 |
| [0016](0016-jarvis-owns-tool-call-lifecycle.md) | Jarvis cancels stale tool runs itself | accepted |
| [0017](0017-compression-sized-for-free-tier.md) | Compression triggered early, sized to the free tier | accepted |
| [0018](0018-what-counts-as-a-barge-in.md) | Barge-in confirmed by `interrupted` or a user transcript | superseded by 0022 |
| [0019](0019-only-speech-leaves-the-machine.md) | Send only speech; end turns after 0.4 s of silence | accepted |
| [0020](0020-what-the-talk-key-does.md) | One key opens, finishes, interrupts and closes | accepted |
| [0021](0021-how-latency-is-measured.md) | Latency from the true end of speech; traces hold no words | accepted |
| [0022](0022-jarvis-marks-the-users-turns.md) | Jarvis marks the user's turns and confirms barge-ins itself | accepted, sending superseded by 0023 |
| [0023](0023-interruptions-go-out-whole.md) | What is said over Jarvis goes out whole; the model judges who it was for | accepted |
| [0024](0024-an-everyday-assistant-too.md) | Jarvis is an everyday assistant as well as a developer's | accepted |
| [0025](0025-memory.md) | Files come in pieces; notes in a Markdown file outlast a run | accepted |
| [0026](0026-a-second-try-for-quiet-speech.md) | A turn the server made nothing of is sent once more, whole | accepted |
| [0027](0027-the-approval-key-and-the-log.md) | The approval key, and a log of everything | accepted |
| [0028](0028-controlling-the-pc.md) | Controlling the PC | accepted |
| [0029](0029-the-look-key.md) | The look key takes a picture; the model has no tool for it | accepted, the second half superseded by 0041 |
| [0030](0030-running-tests-and-editing-files.md) | Running the project's tests and editing its files | accepted |
| [0031](0031-traverse-over-mcp.md) | Traverse over MCP, with a small client of our own | accepted |
| [0032](0032-one-key-for-a-change-and-its-tests.md) | One key press for a change and the tests after it | accepted |
| [0033](0033-one-answer-for-several-results.md) | One answer for all results of a turn | accepted |
| [0034](0034-searching-the-whole-project.md) | One search over all files of the project | accepted |
| [0035](0035-the-display-in-its-own-thread.md) | The display has the main thread, Jarvis another; no qasync | accepted |
| [0036](0036-the-name-is-jarvis.md) | The name is Jarvis | accepted |
| [0037](0037-openwakewords-ready-model.md) | openWakeWord's ready "hey jarvis", fetched by the user | accepted |
| [0038](0038-full-access-if-the-user-wants-it.md) | Full access, if the user asks for it | accepted |
| [0039](0039-started-by-windows.md) | Options are said once, and Windows can start Jarvis | accepted |
| [0040](0040-more-of-the-pc.md) | Tabs, windows, typing, files, lock and sleep | accepted |
| [0041](0041-jarvis-looks-by-itself.md) | Jarvis can look at the screen when it is asked to | accepted |
| [0042](0042-reminders-that-last.md) | Reminders outlive Jarvis | accepted |
| [0043](0043-answers-from-the-web.md) | Answers from the web, with Tavily and Open-Meteo | accepted |
| [0044](0044-big-tasks-go-to-claude-code.md) | Big coding tasks go to Claude Code | accepted |
| [0045](0045-only-the-users-voice.md) | Jarvis can learn the user's voice, and then listens to nobody else | accepted |
| [0046](0046-audio-devices-come-and-go.md) | Jarvis goes on when an audio device goes | accepted |
| [0047](0047-the-name-alone.md) | "Jarvis" is enough to start a conversation | accepted |
| [0048](0048-two-networks-know-the-voice.md) | Two networks decide whose voice it is | accepted |
| [0049](0049-without-limits.md) | Without limits, if the user wants it | accepted |
| [0050](0050-hands-and-a-second-look.md) | Hands for any app, and a second look at what they do | accepted |
| [0051](0051-administrator-if-the-user-wants-it.md) | Administrator rights, if the user wants them | accepted |
| [0052](0052-tasks-in-the-users-chrome.md) | Whole tasks in the user's own Chrome | accepted |
