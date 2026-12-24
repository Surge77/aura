"""The fake backend must behave like a strict real session, or tests built on it lie."""

import pytest

from jarvis.voice.base import AudioOut, Reply, ToolCall, TurnComplete, Usage
from jarvis.voice.fake import FakeBackend, NotConnectedError


async def test_events_arrive_in_order_until_close() -> None:
    fake = FakeBackend()
    await fake.connect()
    fake.emit(AudioOut(b"\x01\x00"), ToolCall("c1", "read_file", {"path": "a.py"}), TurnComplete())
    await fake.close()

    received = [event async for event in fake.events()]

    assert received == [
        AudioOut(b"\x01\x00"),
        ToolCall("c1", "read_file", {"path": "a.py"}),
        TurnComplete(),
    ]


async def test_records_what_the_client_sent() -> None:
    fake = FakeBackend()
    await fake.connect()

    await fake.send_audio(b"\x00\x00")
    await fake.end_turn()
    await fake.send_tool_result("c1", "read_file", {"output": "x"}, Reply.SILENT)

    assert fake.sent_kinds() == ["audio", "end_turn", "tool_result"]
    assert fake.sent[2].payload == {
        "call_id": "c1",
        "name": "read_file",
        "result": {"output": "x"},
        "silent": True,
    }


async def test_sending_before_connect_fails() -> None:
    fake = FakeBackend()
    with pytest.raises(NotConnectedError):
        await fake.send_audio(b"\x00\x00")


async def test_dropped_connection_ends_events_and_blocks_sends() -> None:
    fake = FakeBackend()
    await fake.connect()
    fake.emit(TurnComplete())
    fake.drop_connection()

    assert [e async for e in fake.events()] == [TurnComplete()]
    with pytest.raises(NotConnectedError):
        await fake.end_turn()


async def test_reconnect_records_the_resume_handle() -> None:
    fake = FakeBackend()
    await fake.connect()
    fake.drop_connection()
    await fake.connect(resume_handle="h-2")

    assert fake.connects == [None, "h-2"]
    await fake.send_text("still here")  # usable again after reconnecting


async def test_close_is_idempotent() -> None:
    fake = FakeBackend()
    await fake.connect()
    await fake.close()
    await fake.close()


def test_usage_total() -> None:
    assert Usage(prompt_tokens=185, response_tokens=123).total == 308


async def test_reconnecting_before_reading_the_old_stream_keeps_new_events() -> None:
    fake = FakeBackend()
    await fake.connect()
    fake.drop_connection()  # its close marker is never consumed
    await fake.connect()
    fake.emit(TurnComplete())
    await fake.close()

    assert [e async for e in fake.events()] == [TurnComplete()]
