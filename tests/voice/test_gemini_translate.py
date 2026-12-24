"""Every server message Jarvis acts on, as the events it becomes."""

from __future__ import annotations

import pytest
from google.genai import types

from gemini_messages import audio_part, server
from jarvis.voice.base import (
    AudioOut,
    GoAway,
    HeardText,
    Interrupted,
    ResumptionHandle,
    SaidText,
    ToolCall,
    ToolCallCancelled,
    TurnComplete,
    Usage,
)
from jarvis.voice.duration import parse_duration
from jarvis.voice.gemini_live import translate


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


@pytest.mark.parametrize(
    ("status", "turn_complete", "over"),
    [
        (None, True, True),
        (None, False, False),
        (types.InteractionStatus.INTERACTION_STATUS_UNSPECIFIED, True, True),
        (types.InteractionStatus.IN_PROGRESS, True, False),  # more of the answer may follow
        (types.InteractionStatus.IDLE, True, True),
        (types.InteractionStatus.IDLE, None, True),
    ],
)
def test_interaction_status_decides_completion_when_present(
    status: types.InteractionStatus | None, turn_complete: bool | None, over: bool
) -> None:
    events = translate(server(turn_complete=turn_complete, interaction_status=status))

    assert events == ([TurnComplete()] if over else [])
