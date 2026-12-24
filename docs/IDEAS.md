# Ideas parking lot

Things worth doing that are **not** in v1.0.0. Adding one here is how an idea gets out of the
current milestone. Each entry says why it waits.

| Idea | Why it waits |
|---|---|
| Hold-to-talk (key down / key up) via a low-level keyboard hook | Toggle-to-talk via `RegisterHotKey` is enough to measure latency; a global keyboard hook is a bigger security surface. |
| Switching audio devices without a restart | PortAudio lists devices once per process; re-initialising it under open streams is not worth the risk for v1. Jarvis says what happened instead. |
| OpenAI Realtime as a second voice backend | The `VoiceBackend` protocol allows it; it costs about 5x more per token and adds no measurement v1 needs. |
| VS Code extension that reports active file, selection and diagnostics | Better grounding than title parsing, but a second codebase in a second language. Revisit if the deictic hit rate is poor. |
| UI Automation text from Windows Terminal | Electron and terminal accessibility support is uneven; screenshots cover it for now. |
| Web search | Gemini's built-in search refuses the free tier's key (2026-12-22). It needs a paid tier, or another search service with its own key and a NETWORK rule. |
| Sending messages and mail | The wrong message cannot be taken back. After the approval key has proved itself. |
| Jarvis saying which timer is up | Its voice only exists during a conversation. A chime and a Windows notification do it without opening the microphone. |
| Appending to a file, or changing one | Needs a diff to approve; comes with the patch tool in M4. |
| Paid Gemini tier toggle | v1 runs on the free tier. Screen opt-in only limits screenshots: everything else Jarvis sends, including the contents of files it reads, may be used by Google on the free tier. A paid-tier switch is what changes that; until then the README says so. |
