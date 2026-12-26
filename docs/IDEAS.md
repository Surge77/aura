# Ideas parking lot

Things worth doing that are **not** in v1.0.0. Adding one here is how an idea gets out of the
current milestone. Each entry says why it waits.

| Idea | Why it waits |
|---|---|
| Asking whether the connection is alive before sending a question a second time | When the internet stands still for some seconds, Jarvis now answers twice: it starts, stops and starts again (5 of 100 questions on a bad day). The library hides the connection that would have to be asked. |
| Hold-to-talk (key down / key up) via a low-level keyboard hook | Toggle-to-talk via `RegisterHotKey` is enough to measure latency; a global keyboard hook is a bigger security surface. |
| OpenAI Realtime as a second voice backend | The `VoiceBackend` protocol allows it; it costs about 5x more per token and adds no measurement v1 needs. |
| VS Code extension that reports active file, selection and diagnostics | Better grounding than title parsing, but a second codebase in a second language. Revisit if the deictic hit rate is poor. |
| UI Automation text from Windows Terminal | Electron and terminal accessibility support is uneven; screenshots cover it for now. |
| Sending messages and mail with a tool of its own | Without limits, Jarvis writes them in the open app. A tool for one mail service needs an account and its keys. |
| Jarvis saying which timer is up | Its voice only exists during a conversation. A chime and a Windows notification do it without opening the microphone. |
| The browser's way of working, for other programs | Whole tasks, step by step, in any app: the parts are there (names of the things in a window, clicks, keys, pictures). First see how the browser does in daily use. |
| Paid Gemini tier toggle | v1 runs on the free tier. Screen opt-in only limits screenshots: everything else Jarvis sends, including the contents of files it reads, may be used by Google on the free tier. A paid-tier switch is what changes that; until then the README says so. |
