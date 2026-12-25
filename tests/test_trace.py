from __future__ import annotations

import asyncio
import json
import threading
from pathlib import Path

import numpy as np
import pytest

from helpers import RecordingObserver
from jarvis.session.ports import Onset, State
from jarvis.trace import (
    SoundWatch,
    Trace,
    TracedBackend,
    TracedObserver,
    TracedTurns,
    read_trace,
)
from jarvis.voice.base import (
    AudioOut,
    GoAway,
    HeardText,
    Interrupted,
    Reply,
    SaidText,
    ToolCall,
    TurnComplete,
    Usage,
)
from jarvis.voice.fake import FakeBackend


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def events(trace: Trace) -> list[str]:
    return [r["event"] for r in trace.records]


def test_marks_are_written_as_json_lines_with_times_from_the_start(tmp_path: Path) -> None:
    clock = Clock()
    path = tmp_path / "runs" / "t.jsonl"
    trace = Trace(path, clock=clock)
    clock.now += 0.25
    trace.mark("end_turn")
    clock.now += 0.5
    trace.mark("tool_call", name="read_file")
    trace.close()

    assert read_trace(path) == [
        {"ms": 250.0, "event": "end_turn"},
        {"ms": 750.0, "event": "tool_call", "name": "read_file"},
    ]


def test_a_trace_appends_and_skips_blank_lines(tmp_path: Path) -> None:
    path = tmp_path / "t.jsonl"
    path.write_text(json.dumps({"ms": 1, "event": "old"}) + "\n\n", encoding="utf-8")
    trace = Trace(path)
    trace.mark("new")
    trace.close()
    trace.close()  # twice is fine

    assert [r["event"] for r in read_trace(path)] == ["old", "new"]


def test_marks_from_many_threads_are_all_kept(tmp_path: Path) -> None:
    trace = Trace(tmp_path / "t.jsonl")

    def mark() -> None:
        for _ in range(200):
            trace.mark("x")

    threads = [threading.Thread(target=mark) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    trace.close()

    assert len(read_trace(tmp_path / "t.jsonl")) == 800


async def test_backend_marks_the_first_audio_of_each_answer_only() -> None:
    fake, trace = FakeBackend(), Trace()
    backend = TracedBackend(fake, trace)
    await backend.connect()
    await backend.send_audio(b"\0\0")
    await backend.send_audio(b"\0\0")
    await backend.end_turn()
    fake.emit(
        AudioOut(b"a"),
        AudioOut(b"b"),
        ToolCall("1", "list_dir", {"path": "secret/place"}),
        TurnComplete(),
        AudioOut(b"c"),  # a new answer
        Usage(10, 5),
        GoAway(3.0),
        HeardText("my words"),
        SaidText("its words"),
        Interrupted(),
    )
    fake.drop_connection()
    seen = [event async for event in backend.events()]

    assert len(seen) == 10  # everything passes through
    assert events(trace) == [
        "connected",
        "user_audio",  # the end of the turn is the detector's to mark: this one may be a replay
        "first_audio",
        "tool_call",
        "turn_complete",
        "first_audio",
        "usage",
        "go_away",
        "heard",
        "interrupted",
    ]
    assert "secret" not in json.dumps(trace.records)
    assert "words" not in json.dumps(trace.records)


async def test_backend_passes_calls_through_and_marks_them() -> None:
    fake, trace = FakeBackend(), Trace()
    backend = TracedBackend(fake, trace)
    await backend.connect("handle")
    await backend.send_text("hello")
    await backend.send_tool_result("1", "git_status", {"ok": True}, Reply.SILENT)
    await backend.send_turn(b"\0\0", 'heard "private words"')
    backend.set_compression_trigger(9)
    await backend.close()

    assert fake.sent_kinds() == ["text", "tool_result", "turn"]
    assert fake.compression_triggers == [9]
    assert trace.records[0]["resumed"] is True
    assert trace.records[1] == trace.records[1] | {"event": "end_turn", "text": True}
    assert trace.records[2] | {"ms": 0} == {
        "ms": 0,
        "event": "tool_result",
        "name": "git_status",
        "silent": True,
    }
    assert trace.records[3] | {"ms": 0} == {"ms": 0, "event": "end_turn", "whole": True}


async def test_backend_marks_a_failed_connect() -> None:
    fake, trace = FakeBackend(), Trace()
    fake.fail_connects = 1

    with pytest.raises(ConnectionError):
        await TracedBackend(fake, trace).connect()

    assert events(trace) == ["connect_failed"]


def test_observer_marks_states_and_notices_but_not_captions() -> None:
    inner, trace = RecordingObserver(), Trace()
    observer = TracedObserver(inner, trace)
    observer.on_state(State.SPEAKING)
    observer.on_caption("user", "private words")
    observer.on_notice("Free-tier limit reached")

    assert trace.records[0]["state"] == "speaking"
    assert events(trace) == ["state", "notice"]
    assert "private" not in json.dumps(trace.records)
    assert inner.states == [State.SPEAKING]


async def test_turns_mark_onsets_and_pass_everything_through() -> None:
    class Inner:
        def __init__(self) -> None:
            self.calls: list[str] = []
            self.understood = 3

        def voice_onset(self, *, sure: bool = True) -> Onset:
            self.calls.append("onset")
            return Onset.REFUSED

        def confirm_barge_in(self) -> None:
            self.calls.append("confirm")

        def dismiss_barge_in(self) -> None:
            self.calls.append("dismiss")

        def finish_barge_in(self, pcm: bytes) -> None:
            self.calls.append("finish")

        async def send_audio(self, pcm: bytes) -> None:
            self.calls.append("audio")

        async def end_turn(self) -> None:
            self.calls.append("end")

    inner, trace = Inner(), Trace()
    turns = TracedTurns(inner, trace)

    assert turns.voice_onset() is Onset.REFUSED
    turns.confirm_barge_in()
    turns.dismiss_barge_in()
    turns.finish_barge_in(b"")
    assert turns.understood == 3
    await turns.send_audio(b"")
    await turns.end_turn()
    assert inner.calls == ["onset", "confirm", "dismiss", "finish", "audio", "end"]
    assert events(trace) == [
        "voice_onset",
        "barge_in_confirmed",
        "barge_in_dismissed",
        "end_turn",
    ]


def test_sound_watch_marks_where_sound_starts_after_silence() -> None:
    loud = (np.ones(240, np.int16) * 3000).tobytes()
    quiet = (np.ones(240, np.int16) * 20).tobytes()
    silent = bytes(480)
    blocks = iter([silent, loud, loud, quiet, silent, quiet, loud])
    trace = Trace()
    watch = SoundWatch(lambda frames: next(blocks), trace)

    out = [watch(240) for _ in range(7)]

    assert out[1] == loud
    assert events(trace) == ["first_sound", "first_sound"]  # the fade did not count as new


def test_marking_does_not_wait_for_the_disk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    disk = threading.Event()

    def slow_dumps(record: object) -> str:
        assert disk.wait(5)
        return "{}"

    monkeypatch.setattr("jarvis.trace.json.dumps", slow_dumps)
    trace = Trace(tmp_path / "t.jsonl")
    trace.mark("first_sound")  # on the audio thread: returns although nothing can be written
    assert events(trace) == ["first_sound"]
    assert (tmp_path / "t.jsonl").read_text() == ""
    disk.set()
    trace.close()
    assert (tmp_path / "t.jsonl").read_text() == "{}\n"


def test_trace_is_usable_from_the_event_loop(tmp_path: Path) -> None:
    async def run() -> None:
        trace = Trace(tmp_path / "t.jsonl")
        await asyncio.sleep(0)
        trace.mark("x")
        trace.close()

    asyncio.run(run())
    assert len(read_trace(tmp_path / "t.jsonl")) == 1


def test_a_full_disk_is_reported_and_does_not_stop_the_conversation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def full(record: object) -> str:
        raise OSError("No space left on device")

    monkeypatch.setattr("jarvis.trace.json.dumps", full)
    trace = Trace(tmp_path / "t.jsonl")
    trace.mark("x")
    trace.mark("y")
    trace.close()
    assert events(trace) == ["x", "y"]
    assert "incomplete" in caplog.text
