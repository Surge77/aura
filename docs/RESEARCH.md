# Research

What was checked before any code was written, with dates, so every design decision can be traced
to a source. Numbers drift: anything here older than a few months should be re-checked before it
is quoted.

Researched **2026-12-14**. Sources are listed at the bottom; "unverified" means only third-party
pages said it.

## 1. The voice model

### Options

| Option | Shape | Audio price (per 1M tokens, in / out) | Free tier | Notes |
|---|---|---|---|---|
| **Gemini Live, `gemini-4-live`** | speech to speech over one WebSocket | $3.00 / $12.00 (≈ $0.005 / $0.018 per minute) | yes, 65,000 TPM | "Stable", latest update December 2026. Replaces `gemini-3.8-live`. |
| Gemini Live, `gemini-2.5-flash-native-audio-preview-12-2025` | speech to speech | $3.00 / $12.00 (summary only) | listed | Older; supports affective dialog, `thinkingBudget`. |
| OpenAI Realtime, `gpt-realtime-2` | speech to speech | $32.00 / $64.00 | no | About 5x the Gemini price per token. |
| Chained STT → LLM → TTS | three services | varies | varies | Typically 1–2 s per turn before tuning; interruption has to be built by hand across three streams. |

**Verified on this machine (2026-12-14):** the `GEMINI_API_KEY` in use lists these Live models
through `models.list`: `gemini-4-live`, `gemini-3.8-live`, `gemini-3.8-live-extended-thinking`,
`gemini-3.1-flash-live-preview`, `gemini-2.5-flash-native-audio-preview-12-2025`,
`gemini-4-live-translate`, `gemini-transcribe-live-1`. Whether the free-tier quota is enough for
long sessions is **not yet measured** (spike A).

**Free-tier data use.** Google's pricing page says free-tier content is used to improve its
products and paid-tier content is not. Jarvis is built on the free tier for now, so it never streams
the screen and only sends a frame when the user asks it to look. The README says this plainly.

### Live API facts that shape the design (Google docs)

- **Audio in:** raw 16-bit PCM, 16 kHz, little-endian, MIME `audio/pcm;rate=16000`.
  **Audio out:** raw 16-bit PCM, 24 kHz.
- **Video/images:** individual JPEG or PNG frames, at most 1 frame per second.
- **Session limits:** 15 minutes audio-only and 2 minutes audio+video *without* context-window
  compression. A single connection lives about 10 minutes. 120 s with no client input after setup
  closes the socket (1008), with no `goAway` warning.
- **Context window:** 131,072 input tokens for `gemini-4-live`. Sliding-window compression is
  configured with `contextWindowCompression`; it triggers at 80% of the window by default.
- **Session resumption:** the server sends `sessionResumptionUpdate` handles, valid for 2 hours
  after the session ends. `resumable` is false during function calls and generation.
- **`goAway`** carries `timeLeft` before a planned disconnect.
- **Voice activity detection:** automatic by default, with start/end sensitivity, `prefixPaddingMs`
  and `silenceDurationMs`. `activityHandling: START_OF_ACTIVITY_INTERRUPTS` is the default, so
  speaking over the model interrupts it. Manual `activityStart` / `activityEnd` is possible when
  automatic detection is disabled.
- **Interruption:** the server sends `serverContent.interrupted`; the client must stop playback and
  drop queued audio. Pending tool calls are cancelled with `toolCallCancellation` (`ids`).
- **Tools:** function calling is supported. On `gemini-4-live`, functions are `NON_BLOCKING` by
  default (the model keeps talking while the tool runs); responses can be scheduled `INTERRUPT`,
  `WHEN_IDLE` or `SILENT`. Tool responses are sent by the client (`send_tool_response`); nothing
  runs automatically. Google Search grounding is supported; code execution is not.
- **Thinking:** `thinking_level` MINIMAL (default, fastest), LOW, MEDIUM, HIGH. At LOW and above,
  function calls are async-only.
- **Proactive audio** is always on for `gemini-4-live` (the model may decide not to answer audio
  that is not addressed to it).
- **SDK:** `google-genai` (`from google import genai`), `client.aio.live.connect(...)`,
  `session.send_realtime_input(audio=…, video=…, text=…)`, `session.send_client_content(...)`,
  `session.send_tool_response(...)`, `session.receive()`.
- **Ephemeral tokens** exist (1 min to start, 30 min to use), but they protect *browser* clients
  from holding a long-lived key. Jarvis runs on the same machine as the key, so they add nothing.

**Conflicting reports:** third-party blogs disagree on model names (some still call the current
model "Gemini 3.8 Live"), and Google's own WebSocket API reference still says "The Live API is in
preview" while the model page says "Stable". Jarvis pins the model ID and the SDK version, and its
tests run against a scripted fake backend, so a breaking change shows up in one adapter file.

## 2. Echo and interruption on laptop speakers

- Gemini Live has **no server-side acoustic echo cancellation**; there is an open request for it on
  Google's developer forum. On speakers, the microphone hears Jarvis's own voice, the server's voice
  activity detection treats it as the user speaking, and the model interrupts itself.
- Pipecat's local audio transport uses PyAudio with no echo cancellation. Browser WebRTC stacks
  have AEC, but Jarvis is not a browser app.
- **LiveKit's Python SDK** exposes WebRTC's Audio Processing Module (`livekit.rtc`):
  echo cancellation, noise suppression, high-pass filter, gain control. Frames must be exactly
  10 ms. The canceller needs the far-end (speaker) signal as a reverse stream;
  `MediaDevices.open_input(enable_aec=True)` together with the output player wires this up.
  **Unverified on Windows** until spike B.
- Fallback if AEC fails: half-duplex. The microphone is gated while Jarvis speaks, and the user
  interrupts with the hotkey instead of their voice.

## 3. Wake word

- **openWakeWord** runs small ONNX models on CPU. Its *pretrained* models are licensed
  CC BY-NC-SA, which is awkward for a public MIT project.
- Custom models can be trained with the openWakeWord Colab notebook (under an hour) or the
  community `openwakeword-train` pipeline (TTS-generated positives, real-mic negatives, ONNX export).
- `livekit-wakeword` is built on openWakeWord with a YAML-driven trainer; Windows support for
  training is not confirmed. Plan: train "hey aura" in Colab, run it locally (replaced by ADR-0037).

## 4. Knowing what "this" means

- The foreground window's title and process are cheap and reliable through Win32
  (`GetForegroundWindow`, `GetWindowText`, process name). VS Code's title carries the active file
  and folder.
- Microsoft UI Automation can read the focused control, but Electron apps (VS Code) only expose
  their accessibility tree when launched with `--force-renderer-accessibility`. The main Python
  wrapper (`uiautomation`) shows no activity since 2025. So UIA is optional; titles plus an
  on-demand screenshot come first.
- Screen capture, DPI awareness and multi-monitor geometry are already solved in snipline
  (`capture/`, `platform/`), including negative-origin layouts.

## 5. Prompt injection and consequential actions

- *Design Patterns for Securing LLM Agents against Prompt Injections* (2025) proposes six patterns.
  Their shared rule: once an agent has read untrusted input, that input must be **unable to
  trigger consequential actions**.
- The **dual-LLM** pattern keeps a privileged model away from untrusted data; **CaMeL** (DeepMind)
  has the model propose actions while a deterministic policy outside the model decides.
- A 2026 Sophos write-up notes that no mainstream agent harness has adopted these patterns yet.
- For a voice agent there is one more channel: **audio**. A video playing on the machine, or the
  assistant's own echo, can say "yes, go ahead". So approval for anything that runs code or writes
  a file comes from a physical input (hotkey or HUD click), never from speech.

## 6. Existing work to reuse

| From | What | Into |
|---|---|---|
| snipline | `capture/` (mss backend, frames), `platform/` (DPI awareness, monitor geometry, typed physical/logical rects), `platform/hotkey.py` (RegisterHotKey with clear failure messages) | `jarvis/context/screen.py`, `jarvis/platform/` |
| regin | `permissions.py` (allow / deny / ask, deny-all default), `tools/base.py` (Tool protocol, registry), `tools/mcp.py` (MCP adapter, "ask" floor) | `jarvis/policy.py`, `jarvis/tools/` |
| Traverse | local MCP server for "what calls this?" style questions | M4, over stdio |
| evalgate | golden-set runner, rule scorers, groq judge, CI gate | scores Jarvis's task suite |

## Sources

- Gemini Live API: https://aistudio.google.com/docs/live-api
- Session management: https://aistudio.google.com/docs/live-api/session-management
- Tools in Live: https://aistudio.google.com/docs/live-api/tools
- Pricing: https://aistudio.google.com/docs/pricing
- `gemini-4-live` model page: https://aistudio.google.com/docs/models/gemini-4-live
- Ephemeral tokens: https://aistudio.google.com/docs/live-api/ephemeral-tokens
- OpenAI `gpt-realtime-2`: https://developers.openai.com/api/docs/models/gpt-realtime-2
- Gemini Live AEC request: https://discuss.ai.google.dev/t/gemini-live-api-acoustic-echo-cancellation-needed-for-sip-telephony-deployments/144332
- Pipecat local audio transport: https://reference-server.pipecat.ai/en/stable/api/pipecat.transports.local.audio.html
- LiveKit Python APM: https://docs.livekit.io/reference/python/livekit/rtc/apm.html
- openWakeWord: https://github.com/dscripka/openWakeWord
- openwakeword-train: https://community.home-assistant.io/t/tool-openwakeword-train-train-your-own-wake-words-locally-tts-examples-real-mic-negatives-onnx-tflite-export/1026289
- Prompt-injection design patterns: https://arxiv.org/abs/2506.08837
- Simon Willison on the patterns: https://simonwillison.net/2025/Jun/13/prompt-injection-design-patterns/
- Sophos on the "lethal trifecta" and adoption: https://www.sophos.com/de-de/blog/inside-the-lethal-trifecta-blast-radius-reduction-in-ai-agent-deployments
- Python UIAutomation for Windows: https://github.com/yinkaisheng/Python-UIAutomation-for-Windows
