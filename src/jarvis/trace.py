"""The latency trace: when things happened in a conversation, one JSON object per line.

Wrappers around the seams (the voice backend, the observer, the detector's side of the session,
the speaker's render callback) mark what crosses them, so nothing inside the session changes.
A trace holds timings, states and tool names only: never what was said, read or answered, so it
is safe to attach to a bug report. `jarvis.latency` turns a trace into numbers.
"""

from __future__ import annotations

import json
import logging
import queue
import threading
import time
from collections.abc import AsyncIterator, Callable, Mapping
from pathlib import Path
from typing import Any

import numpy as np

from jarvis.audio.ears import Turns
from jarvis.session.ports import Observer, Onset, State
from jarvis.voice.base import (
    AudioOut,
    GoAway,
    HeardText,
    Interrupted,
    Picture,
    Reply,
    ToolCall,
    TurnComplete,
    Usage,
    VoiceBackend,
    VoiceEvent,
)

log = logging.getLogger(__name__)

Record = dict[str, Any]
SOUND_THRESHOLD = 300  # 16-bit peak; quieter blocks are silence or the tail of a fade


class Trace:
    """Thread-safe: the audio thread marks the first sound, the event loop everything else.

    A thread of its own writes the file: a slow disk must never hold up the speaker.
    """

    def __init__(
        self, path: Path | None = None, *, clock: Callable[[], float] = time.perf_counter
    ) -> None:
        self._clock = clock
        self._start = clock()
        self.records: list[Record] = []
        self._unwritten: queue.SimpleQueue[Record | None] = queue.SimpleQueue()  # None: close
        self._writer: threading.Thread | None = None
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.open("a", encoding="utf-8").close()  # fail here, not on the writer's thread
            self._writer = threading.Thread(
                target=self._write, args=(path,), name="trace", daemon=True
            )
            self._writer.start()

    def now_ms(self) -> float:
        return round((self._clock() - self._start) * 1000, 1)

    def mark(self, event: str, **fields: Any) -> None:
        record: Record = {"ms": self.now_ms(), "event": event, **fields}
        self.records.append(record)
        if self._writer is not None:
            self._unwritten.put(record)

    def close(self) -> None:
        writer, self._writer = self._writer, None
        if writer is not None:
            self._unwritten.put(None)
            writer.join()

    def _write(self, path: Path) -> None:
        try:
            with path.open("a", encoding="utf-8") as file:
                while (record := self._unwritten.get()) is not None:
                    file.write(json.dumps(record) + "\n")
                    file.flush()  # a crash must not lose the turn that explains it
        except OSError:
            log.exception("the trace in %s is incomplete", path)


def read_trace(path: Path) -> list[Record]:
    with path.open(encoding="utf-8") as file:
        return [json.loads(line) for line in file if line.strip()]


class TracedBackend:
    """A `VoiceBackend` that marks what crosses it: the first audio of each answer, not every
    chunk, so a trace stays small."""

    def __init__(self, inner: VoiceBackend, trace: Trace) -> None:
        self._inner = inner
        self._trace = trace
        self._answering = False  # the first chunk of this answer was marked
        self._sending = False  # the first chunk of the user's speech was marked

    async def connect(self, resume_handle: str | None = None) -> None:
        started = self._trace.now_ms()
        try:
            await self._inner.connect(resume_handle)
        except Exception:
            self._trace.mark("connect_failed", took_ms=round(self._trace.now_ms() - started, 1))
            raise
        took = round(self._trace.now_ms() - started, 1)
        self._trace.mark("connected", took_ms=took, resumed=resume_handle is not None)

    async def send_audio(self, pcm: bytes) -> None:
        if not self._sending:
            self._sending = True
            self._trace.mark("user_audio")
        await self._inner.send_audio(pcm)

    async def end_turn(self) -> None:
        self._sending = self._answering = False  # TracedTurns marks it: this may be a replay
        await self._inner.end_turn()

    async def send_turn(self, pcm: bytes, note: str) -> None:
        self._answering = False
        self._trace.mark("end_turn", whole=True)
        await self._inner.send_turn(pcm, note)

    async def send_picture(self, picture: Picture, *, answer: bool = False) -> None:
        self._trace.mark("picture", bytes=len(picture.jpeg))
        await self._inner.send_picture(picture, answer=answer)

    async def send_text(self, text: str, *, answer: bool = True) -> None:
        if answer:
            self._answering = False
            self._trace.mark("end_turn", text=True)
        await self._inner.send_text(text, answer=answer)

    async def send_tool_result(
        self, call_id: str, name: str, result: Mapping[str, Any], how: Reply = Reply.FINAL
    ) -> None:
        self._trace.mark("tool_result", name=name, silent=how is Reply.SILENT)
        await self._inner.send_tool_result(call_id, name, result, how)

    def set_compression_trigger(self, trigger_tokens: int) -> None:
        self._inner.set_compression_trigger(trigger_tokens)

    async def events(self) -> AsyncIterator[VoiceEvent]:
        async for event in self._inner.events():
            self._note(event)
            yield event

    async def close(self) -> None:
        await self._inner.close()

    def _note(self, event: VoiceEvent) -> None:
        match event:
            case AudioOut():
                if not self._answering:
                    self._answering = True
                    self._trace.mark("first_audio")
            case ToolCall(name=name):
                self._trace.mark("tool_call", name=name)
            case HeardText():
                self._trace.mark("heard")
            case Interrupted():
                self._answering = False
                self._trace.mark("interrupted")
            case TurnComplete():
                self._answering = False
                self._trace.mark("turn_complete")
            case Usage(prompt_tokens=prompt, response_tokens=response):
                self._trace.mark("usage", prompt=prompt, response=response)
            case GoAway(seconds_left=left):
                self._trace.mark("go_away", seconds_left=left)
            case _:
                pass


class TracedObserver:
    """Marks state changes and notices; captions pass through untraced."""

    def __init__(self, inner: Observer, trace: Trace) -> None:
        self._inner = inner
        self._trace = trace

    def on_state(self, state: State) -> None:
        self._trace.mark("state", state=str(state))
        self._inner.on_state(state)

    def on_caption(self, who: str, text: str) -> None:
        self._inner.on_caption(who, text)

    def on_notice(self, text: str) -> None:
        self._trace.mark("notice", text=text)  # Jarvis's own words, never the user's
        self._inner.on_notice(text)


class TracedTurns:
    """The session as the voice detector sees it, marking each onset and how a barge-in ended."""

    def __init__(self, inner: Turns, trace: Trace) -> None:
        self._inner = inner
        self._trace = trace

    @property
    def understood(self) -> int:
        return self._inner.understood

    def voice_onset(self, *, sure: bool = True) -> Onset:
        self._trace.mark("voice_onset")
        return self._inner.voice_onset(sure=sure)

    def confirm_barge_in(self) -> None:
        self._trace.mark("barge_in_confirmed")
        self._inner.confirm_barge_in()

    def dismiss_barge_in(self) -> None:
        self._trace.mark("barge_in_dismissed")
        self._inner.dismiss_barge_in()

    def finish_barge_in(self, pcm: bytes) -> None:
        self._inner.finish_barge_in(pcm)

    async def send_audio(self, pcm: bytes) -> None:
        await self._inner.send_audio(pcm)

    async def end_turn(self) -> None:
        self._trace.mark("end_turn")  # here, not when it is sent: a cold connection is a wait too
        await self._inner.end_turn()


class SoundWatch:
    """Wraps the speaker's render callback (audio thread) and marks when sound starts."""

    def __init__(self, render: Callable[[int], bytes], trace: Trace) -> None:
        self._render = render
        self._trace = trace
        self._sounding = False

    def __call__(self, samples: int) -> bytes:
        block = self._render(samples)
        loud = bool(block) and int(np.abs(np.frombuffer(block, np.int16)).max()) > SOUND_THRESHOLD
        if loud and not self._sounding:
            self._trace.mark("first_sound")
        self._sounding = loud or (self._sounding and any(block))
        return block
