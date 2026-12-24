"""What the talk key means: open the microphone, finish, interrupt, or close it again (ADR-0020).

The microphone is open only during a conversation. Audio threads and the hotkey thread leave their
input here and one task works through it, so a key press can never interleave with a frame that is
half processed.
"""

from __future__ import annotations

import asyncio
import time
from collections import deque
from collections.abc import Awaitable, Callable
from functools import partial
from typing import Protocol

from jarvis.audio.devices import AudioDeviceError
from jarvis.audio.ears import Ears
from jarvis.audio.playback import Playback
from jarvis.session.orchestrator import Session
from jarvis.session.ports import Observer, State
from jarvis.voice.base import Picture

IDLE_CLOSE_S = 20.0
_MAX_FRAMES = 500  # 5 s: past this the event loop is badly stuck, and old audio is useless


class Streams(Protocol):
    def open(self) -> float:
        """Start the microphone and the speaker; returns the output latency in seconds."""
        ...

    def close(self) -> None: ...


# Given the callbacks for a microphone frame and for a lost device, builds the streams.
StreamFactory = Callable[[Callable[[bytes], None], Callable[[], None]], Streams]


class Conversation:
    def __init__(
        self,
        session: Session,
        playback: Playback,
        ears: Ears,
        observer: Observer,
        make_streams: StreamFactory,
        *,
        idle_close_s: float = IDLE_CLOSE_S,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._session = session
        self._playback = playback
        self._ears = ears
        self._observer = observer
        self._idle_close_s = idle_close_s
        self._clock = clock
        self._loop = asyncio.get_running_loop()
        self._streams = make_streams(self._frame_arrived, self._device_lost)
        self._signals: deque[Callable[[], Awaitable[None]]] = deque()
        self._frames: deque[bytes] = deque(maxlen=_MAX_FRAMES)
        self._wake = asyncio.Event()
        self._active_at = 0.0
        self.open = False
        self.dropped_frames = 0

    # --- called from any thread ----------------------------------------------------------------

    def press(self) -> None:
        """The talk key."""
        self._loop.call_soon_threadsafe(self._signal, self._on_press)

    def look(self, take: Callable[[], Picture | None]) -> None:
        """The look key: like the talk key, but it never ends or closes. `take` may block."""
        moment = self._session.sight.moment
        if picture := take():
            self._loop.call_soon_threadsafe(self._signal, partial(self._on_look, picture, moment))

    def _device_lost(self) -> None:
        self._loop.call_soon_threadsafe(self._signal, self._on_lost)

    def _frame_arrived(self, frame: bytes) -> None:
        self._loop.call_soon_threadsafe(self._enqueue, frame)

    # --- the event loop ------------------------------------------------------------------------

    def _signal(self, handler: Callable[[], Awaitable[None]]) -> None:
        self._signals.append(handler)
        self._wake.set()

    def _enqueue(self, frame: bytes) -> None:
        if len(self._frames) == self._frames.maxlen:
            self.dropped_frames += 1  # the oldest goes; the count makes overload visible
        self._frames.append(frame)
        self._wake.set()

    async def run(self) -> None:
        """Handle keys and frames until cancelled."""
        try:
            while True:
                await self._wake.wait()
                self._wake.clear()
                while self._signals or self._frames:
                    if self._signals:
                        await self._signals.popleft()()
                    elif self.open:
                        await self._ears.hear(self._frames.popleft())
                        self._watch_for_silence()
                    else:
                        self._frames.clear()  # arrived while the microphone was closing
        finally:
            self._close()

    async def _on_press(self) -> None:
        if not self.open:
            self._start()
        elif self._ears.has_turn:
            await self._ears.finish()  # "that's all": answer without waiting for the silence
        elif self._playback.playing or self._session.busy:
            self._ears.forget()
            if not self._session.begin_turn():
                self._close()
        else:
            self._close()

    async def _on_look(self, picture: Picture, moment: int) -> None:
        if moment != self._session.sight.moment:  # it must not go out with other words
            self._observer.on_notice("That picture came too late. Press the look key again.")
            return
        if not self.open:
            self._start()
        elif not self._ears.has_turn and (self._playback.playing or self._session.busy):
            await self._on_press()  # interrupts Jarvis
        if self.open:
            self._active_at = self._clock()
            self._session.sight.show(picture)

    async def _on_lost(self) -> None:
        if self.open:
            self._close()
            self._observer.on_notice("The audio device went away. Restart Jarvis to pick another.")

    def _start(self) -> None:
        try:
            self._playback.connect(self._streams.open())
        except AudioDeviceError as exc:
            self._observer.on_notice(str(exc))
            return
        self.open = True
        self._active_at = self._clock()
        if not self._session.begin_turn():  # after opening: "listening" means it really is
            self._close()

    def _close(self) -> None:
        if not self.open:
            return
        self.open = False
        self._streams.close()
        self._playback.disconnect()
        self._frames.clear()
        self._ears.forget()
        self._session.hush()

    def _watch_for_silence(self) -> None:
        """A microphone nobody is using should not stay open."""
        now = self._clock()
        if self._ears.talking or self._playback.playing or self._session.busy:
            self._active_at = now
        elif self._session.state is State.THINKING:
            self._session.hush()  # it was noise, and noise is never answered
        elif now - self._active_at >= self._idle_close_s:
            self._close()
            self._observer.on_notice("Stopped listening: nobody has spoken for a while.")
