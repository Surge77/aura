"""The Gemini adapter's configuration and socket handling, checked without opening a socket."""

from __future__ import annotations

import contextlib
from collections.abc import AsyncGenerator, AsyncIterator
from typing import Any

import pytest
from google.genai import errors, types
from websockets.exceptions import ConnectionClosed

from gemini_messages import audio_part, server
from jarvis.voice.base import (
    AudioOut,
    NotConnectedError,
    OverQuota,
    Picture,
    Reply,
    ResumeRefusedError,
    TurnComplete,
)
from jarvis.voice.gemini_live import GeminiLiveBackend, LiveSession, LiveSettings, build_config

DECLARATION = {
    "name": "read_file",
    "description": "Read a file.",
    "parameters": {"type": "object", "properties": {"path": {"type": "string"}}},
}


# --- build_config ----------------------------------------------------------------------------


def test_config_declares_non_blocking_tools_with_json_schema() -> None:
    config = build_config(LiveSettings(), [DECLARATION], resume_handle=None, trigger_tokens=24_000)

    dumped = config.model_dump(exclude_none=True, mode="json")
    [fn] = dumped["tools"][0]["function_declarations"]
    assert fn["name"] == "read_file"
    assert fn["behavior"] == "NON_BLOCKING"
    assert fn["parameters_json_schema"] == DECLARATION["parameters"]


def test_config_always_enables_resumption_compression_and_transcripts() -> None:
    config = build_config(
        LiveSettings(system_instruction=lambda: "Be brief."),
        [],
        resume_handle="h1",
        trigger_tokens=24_000,
    )

    dumped = config.model_dump(exclude_none=True, mode="json")
    assert "tools" not in dumped
    assert config.session_resumption == types.SessionResumptionConfig(handle="h1")
    assert config.context_window_compression is not None
    assert config.context_window_compression.trigger_tokens == 24_000
    window = config.context_window_compression.sliding_window
    assert window is not None
    assert window.target_tokens == 12_000
    assert config.input_audio_transcription is not None
    assert config.output_audio_transcription is not None
    assert dumped["system_instruction"] == "Be brief."


def test_a_lowered_trigger_keeps_the_target_below_it() -> None:
    config = build_config(LiveSettings(), [], resume_handle=None, trigger_tokens=8_000)

    assert config.context_window_compression is not None
    window = config.context_window_compression.sliding_window
    assert window is not None
    assert window.target_tokens == 4_000


# --- the backend over a stub session ---------------------------------------------------------


class StubSession:
    """Behaves like the SDK: receive() stops after each turn, a closed socket raises APIError."""

    def __init__(self, messages: list[types.LiveServerMessage]) -> None:
        self.messages = messages
        self.calls: list[tuple[str, Any]] = []
        self.closed_socket = False
        self.why = errors.APIError(1000, {"error": {"message": "closed"}})

    async def send_realtime_input(
        self,
        *,
        audio: types.Blob | None = None,
        activity_start: types.ActivityStart | None = None,
        activity_end: types.ActivityEnd | None = None,
    ) -> None:
        if self.closed_socket:
            raise ConnectionClosed(None, None)
        sent = audio if audio is not None else "start" if activity_start else "end"
        self.calls.append(("realtime", sent if activity_end is None else "end"))

    async def send_client_content(self, *, turns: types.Content, turn_complete: bool) -> None:
        self.calls.append(("content", (turns, turn_complete)))

    async def send_tool_response(self, *, function_responses: list[types.FunctionResponse]) -> None:
        self.calls.append(("tool", function_responses))

    async def receive(self) -> AsyncIterator[types.LiveServerMessage]:
        while self.messages:
            msg = self.messages.pop(0)
            yield msg
            if msg.server_content and msg.server_content.turn_complete:
                return
        raise self.why


class Connector:
    def __init__(self, session: StubSession) -> None:
        self.session = session
        self.configs: list[tuple[str, types.LiveConnectConfig]] = []
        self.exits = 0

    @contextlib.asynccontextmanager
    async def __call__(
        self, model: str, config: types.LiveConnectConfig
    ) -> AsyncGenerator[LiveSession]:
        self.configs.append((model, config))
        try:
            yield self.session
        finally:
            self.exits += 1


def backend(messages: list[types.LiveServerMessage] | None = None) -> tuple[Any, Connector]:
    connector = Connector(StubSession(messages or []))
    return GeminiLiveBackend([DECLARATION], connector=connector), connector


async def test_connect_passes_the_model_and_the_resume_handle() -> None:
    live, connector = backend()
    live.set_compression_trigger(10_000)
    await live.connect(resume_handle="h9")

    [(model, config)] = connector.configs
    assert model == "gemini-4-live"
    assert config.session_resumption == types.SessionResumptionConfig(handle="h9")
    assert config.context_window_compression is not None
    assert config.context_window_compression.trigger_tokens == 10_000


async def test_sends_map_to_the_sdk() -> None:
    live, connector = backend()
    await live.connect()

    await live.send_audio(b"\x00\x00")
    await live.end_turn()
    await live.send_text("hello")
    await live.send_turn(b"\x01\x00", "a note")
    await live.send_tool_result("c1", "read_file", {"output": "x"})
    await live.send_tool_result("c2", "read_file", {"error": "gone"}, Reply.SILENT)
    await live.send_tool_result("c3", "open_link", {"status": "waits"}, Reply.INTERIM)

    calls = connector.session.calls
    assert calls[0] == ("realtime", "start")  # the user's turn, marked by Jarvis (ADR-0022)
    assert calls[1] == ("realtime", types.Blob(data=b"\x00\x00", mime_type="audio/pcm;rate=16000"))
    assert calls[2] == ("realtime", "end")
    turns, complete = calls[3][1]
    assert turns.parts[0].text == "hello"
    assert complete is True
    turns, complete = calls[4][1]
    assert turns.parts[0].inline_data == types.Blob(
        data=b"\x01\x00", mime_type="audio/pcm;rate=16000"
    )
    assert turns.parts[1].text == "a note"  # after the speech it is about
    assert complete is True
    [answered] = calls[5][1]
    assert (answered.id, answered.response) == ("c1", {"output": "x"})
    assert answered.scheduling == types.FunctionResponseScheduling.WHEN_IDLE
    assert answered.will_continue is None
    assert calls[6][1][0].scheduling == types.FunctionResponseScheduling.SILENT
    assert calls[7][1][0].will_continue is True


async def test_the_server_leaves_turn_taking_to_jarvis() -> None:
    live, connector = backend()
    await live.connect()

    [(_, config)] = connector.configs
    assert config.realtime_input_config is not None
    detection = config.realtime_input_config.automatic_activity_detection
    assert detection is not None and detection.disabled is True
    handling = config.realtime_input_config.activity_handling
    assert handling == types.ActivityHandling.START_OF_ACTIVITY_INTERRUPTS


async def test_each_turn_is_marked_once_and_a_reconnect_starts_over() -> None:
    live, connector = backend()
    await live.connect()

    await live.end_turn()  # nothing said: nothing to end
    await live.send_audio(b"\x00\x00")
    await live.send_audio(b"\x00\x00")
    await live.connect()  # dropped mid-sentence
    await live.send_audio(b"\x00\x00")
    await live.end_turn()

    kinds = [sent if isinstance(sent, str) else "audio" for _, sent in connector.session.calls]
    assert kinds == ["start", "audio", "audio", "start", "audio", "end"]


async def test_events_span_turns_and_end_when_the_socket_closes() -> None:
    live, _ = backend(
        [server(turn_complete=True), server(model_turn=types.Content(parts=[audio_part(b"\x01")]))]
    )
    await live.connect()

    assert [e async for e in live.events()] == [TurnComplete(), AudioOut(b"\x01")]


async def test_using_it_before_connect_or_after_close_fails() -> None:
    live, connector = backend()
    with pytest.raises(NotConnectedError):
        await live.send_text("early")

    await live.connect()
    await live.close()
    await live.close()

    assert connector.exits == 1
    with pytest.raises(NotConnectedError):
        await live.end_turn()


async def test_a_refusal_for_the_quota_is_told_from_any_other_end() -> None:
    live, connector = backend()
    await live.connect()
    assert [event async for event in live.events()] == []

    reason = "You exceeded your current quota, please check your plan and billing details."
    connector.session.why = errors.APIError(1011, reason)
    assert [event async for event in live.events()] == [OverQuota()]


async def test_a_socket_the_server_closed_reads_as_not_connected() -> None:
    live, connector = backend()
    await live.connect()
    connector.session.closed_socket = True

    with pytest.raises(NotConnectedError, match="server closed"):
        await live.send_audio(b"\x00\x00")


async def test_reconnecting_closes_the_previous_connection() -> None:
    live, connector = backend()
    await live.connect()
    await live.connect(resume_handle="h1")

    assert connector.exits == 1
    assert len(connector.configs) == 2


async def test_a_picture_joins_the_turn_without_ending_it() -> None:
    live, connector = backend()
    await live.connect()
    await live.send_picture(Picture(b"jpeg", "[the screen]"))
    turns, complete = connector.session.calls[0][1]
    assert turns.parts[0].inline_data == types.Blob(data=b"jpeg", mime_type="image/jpeg")
    assert turns.parts[1].text == "[the screen]"
    assert complete is False


async def test_a_refused_resume_is_told_from_a_line_that_is_down() -> None:
    def failing(error: Exception) -> GeminiLiveBackend:
        def connect(model: str, config: types.LiveConnectConfig) -> Any:
            raise error

        return GeminiLiveBackend([], connector=connect)

    refused = errors.APIError(1008, "session is already connected to an existing client")
    with pytest.raises(ResumeRefusedError, match="already connected"):
        await failing(refused).connect("h1")
    with pytest.raises(errors.APIError):
        await failing(refused).connect()
    for down in (TimeoutError(), errors.APIError(1006, "abnormal closure")):
        with pytest.raises(type(down)):
            await failing(down).connect("h1")
