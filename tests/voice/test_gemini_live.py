"""The Gemini adapter's mapping to and from the SDK, checked without opening a socket."""

from __future__ import annotations

import contextlib
from collections.abc import AsyncGenerator, AsyncIterator
from typing import Any

import pytest
from google.genai import errors, types
from websockets.exceptions import ConnectionClosed

from aura.voice.base import (
    AudioOut,
    GoAway,
    HeardText,
    Interrupted,
    NotConnectedError,
    ResumptionHandle,
    SaidText,
    ToolCall,
    ToolCallCancelled,
    TurnComplete,
    Usage,
)
from aura.voice.gemini_live import (
    GeminiLiveBackend,
    LiveSession,
    LiveSettings,
    build_config,
    parse_duration,
    translate,
)

DECLARATION = {
    "name": "read_file",
    "description": "Read a file.",
    "parameters": {"type": "object", "properties": {"path": {"type": "string"}}},
}


def server(**content: Any) -> types.LiveServerMessage:
    return types.LiveServerMessage(server_content=types.LiveServerContent(**content))


def audio_part(pcm: bytes) -> types.Part:
    return types.Part(inline_data=types.Blob(data=pcm, mime_type="audio/pcm;rate=24000"))


# --- translate -------------------------------------------------------------------------------


def test_a_content_message_keeps_the_handling_order() -> None:
    msg = server(
        input_transcription=types.Transcription(text="hi"),
        model_turn=types.Content(parts=[audio_part(b"\x01\x00"), audio_part(b"\x02\x00")]),
        output_transcription=types.Transcription(text="Hello"),
        turn_complete=True,
    )

    assert translate(msg) == [
        HeardText("hi"),
        AudioOut(b"\x01\x00"),
        AudioOut(b"\x02\x00"),
        SaidText("Hello"),
        TurnComplete(),
    ]


def test_interrupted() -> None:
    assert translate(server(interrupted=True)) == [Interrupted()]


def test_tool_calls_keep_ids_and_args_and_skip_unanswerable_ones() -> None:
    msg = types.LiveServerMessage(
        tool_call=types.LiveServerToolCall(
            function_calls=[
                types.FunctionCall(id="c1", name="read_file", args={"path": "a.py"}),
                types.FunctionCall(name="read_file", args={}),  # no id
            ]
        )
    )

    assert translate(msg) == [ToolCall("c1", "read_file", {"path": "a.py"})]


def test_session_control_messages() -> None:
    msg = types.LiveServerMessage(
        tool_call_cancellation=types.LiveServerToolCallCancellation(ids=["c1", "c2"]),
        go_away=types.LiveServerGoAway(time_left="9.5s"),
        session_resumption_update=types.LiveServerSessionResumptionUpdate(
            new_handle="h1", resumable=True
        ),
    )

    assert translate(msg) == [
        ToolCallCancelled(("c1", "c2")),
        GoAway(9.5),
        ResumptionHandle("h1", resumable=True),
    ]


def test_usage_counts_tool_input_and_thinking_as_billed() -> None:
    msg = types.LiveServerMessage(
        usage_metadata=types.UsageMetadata(
            prompt_token_count=195,
            tool_use_prompt_token_count=5,
            response_token_count=59,
            thoughts_token_count=32,
            total_token_count=291,
        )
    )

    assert translate(msg) == [Usage(prompt_tokens=200, response_tokens=91)]


@pytest.mark.parametrize(
    ("text", "seconds"), [("10s", 10.0), ("1.500s", 1.5), (None, 0.0), ("soon", 0.0)]
)
def test_parse_duration(text: str | None, seconds: float) -> None:
    assert parse_duration(text) == seconds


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
        LiveSettings(system_instruction="Be brief."), [], resume_handle="h1", trigger_tokens=24_000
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

    async def send_realtime_input(
        self, *, audio: types.Blob | None = None, audio_stream_end: bool | None = None
    ) -> None:
        if self.closed_socket:
            raise ConnectionClosed(None, None)
        self.calls.append(("realtime", audio if audio is not None else audio_stream_end))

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
        raise errors.APIError(1000, {"error": {"message": "closed"}})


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
    await live.send_tool_result("c1", "read_file", {"output": "x"})
    await live.send_tool_result("c2", "read_file", {"error": "gone"}, silent=True)

    calls = connector.session.calls
    assert calls[0] == ("realtime", types.Blob(data=b"\x00\x00", mime_type="audio/pcm;rate=16000"))
    assert calls[1] == ("realtime", True)
    turns, complete = calls[2][1]
    assert turns.parts[0].text == "hello"
    assert complete is True
    [answered] = calls[3][1]
    assert (answered.id, answered.response) == ("c1", {"output": "x"})
    assert answered.scheduling == types.FunctionResponseScheduling.WHEN_IDLE
    assert calls[4][1][0].scheduling == types.FunctionResponseScheduling.SILENT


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
