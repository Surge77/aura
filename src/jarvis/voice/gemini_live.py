"""Gemini Live adapter: the only module that imports google-genai (ADR-0002).

`build_config()` and `translate()` are pure, so the vendor mapping is tested offline. The socket
is reached through a `Connector`, which tests replace; the live path is exercised by
`spikes/d_session_smoke.py`.
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import AsyncIterator, Callable, Generator, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from typing import Any, Protocol

from google import genai
from google.genai import errors, types
from google.genai.live import ConnectionClosed

from jarvis.voice.base import (
    IN_RATE,
    AudioOut,
    GoAway,
    HeardText,
    Interrupted,
    NotConnectedError,
    OverQuota,
    Picture,
    Reply,
    ResumeRefusedError,
    ResumptionHandle,
    SaidText,
    ToolCall,
    ToolCallCancelled,
    TurnComplete,
    Usage,
    VoiceEvent,
)
from jarvis.voice.duration import parse_duration

log = logging.getLogger(__name__)

MODEL = "gemini-4-live"
_AUDIO_MIME = f"audio/pcm;rate={IN_RATE}"


@dataclass(frozen=True)
class LiveSettings:
    model: str = MODEL
    system_instruction: Callable[[], str] = str  # asked at every connect: the notes change
    # ADR-0017: compress early, so one turn's prompt stays far below the free tier's 65k/min.
    compression_trigger_tokens: int = 24_000
    compression_target_tokens: int = 12_000


class LiveSession(Protocol):
    """The part of google-genai's `AsyncSession` that Jarvis uses."""

    async def send_realtime_input(
        self,
        *,
        audio: types.Blob | None = None,
        activity_start: types.ActivityStart | None = None,
        activity_end: types.ActivityEnd | None = None,
    ) -> None: ...

    async def send_client_content(self, *, turns: types.Content, turn_complete: bool) -> None: ...

    async def send_tool_response(
        self, *, function_responses: list[types.FunctionResponse]
    ) -> None: ...

    def receive(self) -> AsyncIterator[types.LiveServerMessage]: ...


Connector = Callable[[str, types.LiveConnectConfig], AbstractAsyncContextManager[LiveSession]]


def gemini_connector() -> Connector:
    """Connect with the key in GEMINI_API_KEY (ADR-0012); the SDK reads it, Jarvis never logs it."""
    client = genai.Client(http_options=types.HttpOptions(api_version="v1beta"))

    def connect(
        model: str, config: types.LiveConnectConfig
    ) -> AbstractAsyncContextManager[LiveSession]:
        return client.aio.live.connect(model=model, config=config)

    return connect


def build_config(
    settings: LiveSettings,
    declarations: Sequence[Mapping[str, Any]],
    *,
    resume_handle: str | None,
    trigger_tokens: int,
) -> types.LiveConnectConfig:
    functions = [
        types.FunctionDeclaration(
            name=d["name"],
            description=d["description"],
            parameters_json_schema=dict(d["parameters"]),
            # The model keeps talking while a tool runs; Jarvis owns the call (ADR-0016).
            behavior=types.Behavior.NON_BLOCKING,
        )
        for d in declarations
    ]
    return types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        system_instruction=settings.system_instruction() or None,
        tools=[types.Tool(function_declarations=functions)] if functions else None,
        # Jarvis's voice detector marks the user's turns, and its start cuts the model off: the
        # server's own detection missed 7 of 10 spoken interruptions out loud (ADR-0022).
        realtime_input_config=types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(disabled=True),
            activity_handling=types.ActivityHandling.START_OF_ACTIVITY_INTERRUPTS,
        ),
        # Always on, so any connection can be resumed later (ADR-0007).
        session_resumption=types.SessionResumptionConfig(handle=resume_handle),
        context_window_compression=types.ContextWindowCompressionConfig(
            trigger_tokens=trigger_tokens,
            sliding_window=types.SlidingWindow(
                target_tokens=min(settings.compression_target_tokens, trigger_tokens // 2)
            ),
        ),
    )


def _turn_is_over(content: types.LiveServerContent) -> bool:
    """The SDK's own completion rule: `interaction_status` decides when the server sends it.

    The SDK's `receive()` keeps reading until IDLE, so reporting a bare `turn_complete` with work
    still in progress would let the link recycle a connection whose answer is not finished.
    gemini-4-live sent no status on 2026-12-20, so there `turn_complete` decides.
    """
    status = content.interaction_status
    if status is None or status == types.InteractionStatus.INTERACTION_STATUS_UNSPECIFIED:
        return bool(content.turn_complete)
    return status == types.InteractionStatus.IDLE


def translate(msg: types.LiveServerMessage) -> list[VoiceEvent]:
    """One server message as Jarvis events, in the order the session should handle them."""
    out: list[VoiceEvent] = []
    content = msg.server_content
    if content is not None:
        if content.input_transcription and content.input_transcription.text:
            out.append(HeardText(content.input_transcription.text))
        if content.model_turn and content.model_turn.parts:
            out.extend(
                AudioOut(part.inline_data.data)
                for part in content.model_turn.parts
                if part.inline_data and part.inline_data.data
            )
        if content.output_transcription and content.output_transcription.text:
            out.append(SaidText(content.output_transcription.text))
        if content.interrupted:
            out.append(Interrupted())
        if _turn_is_over(content):
            out.append(TurnComplete())
    if msg.tool_call and msg.tool_call.function_calls:
        for call in msg.tool_call.function_calls:
            if call.id and call.name:
                out.append(ToolCall(call.id, call.name, dict(call.args or {})))
            else:  # a call without an id can never be answered
                log.warning("ignoring a tool call without an id or name: %r", call.name)
    if msg.tool_call_cancellation and msg.tool_call_cancellation.ids:
        out.append(ToolCallCancelled(tuple(msg.tool_call_cancellation.ids)))
    if msg.go_away is not None:
        out.append(GoAway(parse_duration(msg.go_away.time_left)))
    update = msg.session_resumption_update
    if update is not None:
        out.append(ResumptionHandle(update.new_handle or "", bool(update.resumable)))
    if msg.usage_metadata is not None:
        usage = msg.usage_metadata
        # Billed input includes tool results; billed output includes thinking (spike A totals).
        prompt = (usage.prompt_token_count or 0) + (usage.tool_use_prompt_token_count or 0)
        response = (usage.response_token_count or 0) + (usage.thoughts_token_count or 0)
        out.append(Usage(prompt, response))
    return out


class GeminiLiveBackend:
    """`VoiceBackend` over one Gemini Live connection at a time."""

    def __init__(
        self,
        declarations: Sequence[Mapping[str, Any]],
        settings: LiveSettings | None = None,
        connector: Connector | None = None,
    ) -> None:
        self._declarations = [dict(d) for d in declarations]
        self._settings = settings or LiveSettings()
        self._connector = connector
        self._trigger = self._settings.compression_trigger_tokens
        self._stack: contextlib.AsyncExitStack | None = None
        self._session: LiveSession | None = None
        self._user_active = False  # activity_start sent, activity_end not yet

    def set_compression_trigger(self, trigger_tokens: int) -> None:
        self._trigger = max(2, trigger_tokens)

    async def connect(self, resume_handle: str | None = None) -> None:
        await self.close()
        if self._connector is None:
            self._connector = gemini_connector()
        config = build_config(
            self._settings,
            self._declarations,
            resume_handle=resume_handle,
            trigger_tokens=self._trigger,
        )
        stack = contextlib.AsyncExitStack()
        try:
            session = await stack.enter_async_context(self._connector(self._settings.model, config))
        except BaseException as exc:
            await stack.aclose()
            if resume_handle and isinstance(exc, errors.APIError) and exc.code in (1007, 1008):
                raise ResumeRefusedError(str(exc)) from exc  # 1006 is a line that is down
            raise
        self._stack, self._session, self._user_active = stack, session, False

    def _require(self) -> LiveSession:
        if self._session is None:
            raise NotConnectedError("session is not connected")
        return self._session

    async def send_audio(self, pcm: bytes) -> None:
        session = self._require()
        with _closed_as_not_connected():
            if not self._user_active:
                await session.send_realtime_input(activity_start=types.ActivityStart())
                self._user_active = True
            await session.send_realtime_input(audio=types.Blob(data=pcm, mime_type=_AUDIO_MIME))

    async def end_turn(self) -> None:
        session = self._require()
        if not self._user_active:  # nothing was said on this connection
            return
        with _closed_as_not_connected():
            await session.send_realtime_input(activity_end=types.ActivityEnd())
        self._user_active = False

    async def send_turn(self, pcm: bytes, note: str) -> None:
        speech = types.Part.from_bytes(data=pcm, mime_type=_AUDIO_MIME)
        await self._send_whole(speech, types.Part(text=note))

    async def send_text(self, text: str, *, answer: bool = True) -> None:
        await self._send_whole(types.Part(text=text), turn_complete=answer)

    async def send_picture(self, picture: Picture, *, answer: bool = False) -> None:
        image = types.Part.from_bytes(data=picture.jpeg, mime_type="image/jpeg")
        await self._send_whole(image, types.Part(text=picture.note), turn_complete=answer)

    async def _send_whole(self, *parts: types.Part, turn_complete: bool = True) -> None:
        turn = types.Content(role="user", parts=[*parts])
        with _closed_as_not_connected():
            await self._require().send_client_content(turns=turn, turn_complete=turn_complete)

    async def send_tool_result(
        self, call_id: str, name: str, result: Mapping[str, Any], how: Reply = Reply.FINAL
    ) -> None:
        when = types.FunctionResponseScheduling
        response = types.FunctionResponse(id=call_id, name=name, response=dict(result))
        response.scheduling = when.SILENT if how is Reply.SILENT else when.WHEN_IDLE
        response.will_continue = how is Reply.INTERIM or None
        with _closed_as_not_connected():
            await self._require().send_tool_response(function_responses=[response])

    async def events(self) -> AsyncIterator[VoiceEvent]:
        session = self._require()
        try:
            while True:  # receive() stops after each turn; the connection outlives turns
                async for msg in session.receive():
                    for event in translate(msg):
                        yield event
        except errors.APIError as exc:
            # The SDK reports every close this way, including our own (code 1000).
            log.info("live connection closed: %s", exc.code)
            if "quota" in str(exc).lower():
                yield OverQuota()

    async def close(self) -> None:
        stack, self._stack, self._session = self._stack, None, None
        if stack:
            try:
                await stack.aclose()
            except Exception:
                log.debug("closing an already broken connection", exc_info=True)


@contextlib.contextmanager
def _closed_as_not_connected() -> Generator[None]:
    try:
        yield
    except ConnectionClosed as exc:
        raise NotConnectedError("the server closed the connection") from exc
