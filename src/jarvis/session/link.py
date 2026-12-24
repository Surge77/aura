"""Keeps one voice connection warm and hides the Live API's limits (ADR-0007, ADR-0014).

The session talks to a `Link`, never to the backend directly. The link
- connects before the user speaks, resuming with the newest resumable handle;
- reconnects after `goAway` (once the current turn is over, if time allows) and after unexpected
  closes, backing off on repeated failures and going offline after the last try;
- recycles a connection idle for 100 s, before the server's silent cut-off at 120 s;
- buffers user input while no connection is ready, and replays it in order once one is.
Every connect attempt is recorded with its reason and duration, for the latency trace.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import math
import time
from collections.abc import AsyncIterator, Callable, Mapping
from typing import Any

from jarvis.session.activity import TurnActivity
from jarvis.session.buffer import InputBuffer, Pending
from jarvis.session.events import (
    ConnectAttempt,
    Connected,
    Disconnected,
    LinkEvent,
    LinkSettings,
    LinkState,
    Stop,
)
from jarvis.session.recap import Recap
from jarvis.voice.base import (
    GoAway,
    Picture,
    Reply,
    ResumeRefusedError,
    ResumptionHandle,
    VoiceBackend,
    VoiceEvent,
)

log = logging.getLogger(__name__)


class Link:
    def __init__(
        self,
        backend: VoiceBackend,
        settings: LinkSettings | None = None,
        *,
        busy: Callable[[], bool] = lambda: False,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._backend = backend
        self._settings = settings or LinkSettings()
        self._external_busy = busy  # e.g. tool calls still running
        self._clock = clock
        self._queue: asyncio.Queue[LinkEvent | Stop] = asyncio.Queue()
        self.buffer = InputBuffer(self._settings.max_buffered_audio_s)  # counts dropped audio
        self.state = LinkState.STOPPED
        self.generation = 0
        self.handle: str | None = None
        self.attempts: list[ConnectAttempt] = []
        self.cold = False  # some input waited for a connection; the session resets it per turn
        self.activity = TurnActivity(clock, self._settings.answer_wait_s)
        self._recap = Recap()  # for a connection that cannot have the history
        self._fresh = False  # the next connection starts a new conversation
        self._last_input = 0.0
        self._plan: tuple[str, float] | None = None  # (reason, deadline) of a wanted reconnect
        self._plan_event = asyncio.Event()
        self._revive = asyncio.Event()
        self._supervisor: asyncio.Task[None] | None = None

    # --- control ---------------------------------------------------------------------------

    def start(self) -> None:
        if self._supervisor is None:
            self._supervisor = asyncio.create_task(self._supervise(), name="voice-link")

    async def close(self) -> None:
        supervisor, self._supervisor = self._supervisor, None
        if supervisor is not None:
            supervisor.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await supervisor
        await self._backend.close()
        self.state = LinkState.STOPPED
        self._queue.put_nowait(Stop())

    def ensure_ready(self) -> None:
        """The user wants to talk: if the link gave up, try again now."""
        if self.state is LinkState.OFFLINE:
            self._revive.set()

    def recycle(self, reason: str = "request", *, fresh: bool = False) -> None:
        """Reconnect once the current turn is over: resuming, or `fresh` with no history."""
        self._fresh = self._fresh or fresh
        self._request(reason, math.inf)

    def set_compression_trigger(self, trigger_tokens: int) -> None:
        self._backend.set_compression_trigger(trigger_tokens)

    @property
    def generating(self) -> bool:
        return self.activity.generating

    @property
    def busy(self) -> bool:
        waiting = len(self.buffer) > 0 and self.state is not LinkState.OFFLINE
        return waiting or self.activity.busy or self._external_busy()

    async def events(self) -> AsyncIterator[LinkEvent]:
        """Server events across every connection, with a marker at each boundary."""
        while not isinstance(item := await self._queue.get(), Stop):
            yield item

    # --- input -----------------------------------------------------------------------------

    # A picture goes with the words about it: on one connection, or not at all.

    async def send_audio(self, pcm: bytes, picture: Picture | None = None) -> None:
        self.activity.user_talks()
        await self._send(Pending("audio", pcm, "", picture, self.buffer.batch))

    async def end_turn(self) -> None:
        self.activity.user_finishes()
        await self._send(Pending("end_turn"))

    async def send_turn(self, pcm: bytes, note: str, picture: Picture | None = None) -> None:
        self.activity.user_finishes()
        await self._send(Pending("turn", pcm, note, picture, self.buffer.batch))

    async def send_text(self, text: str, picture: Picture | None = None) -> None:
        self.activity.user_finishes()
        await self._send(Pending("text", b"", text, picture, self.buffer.batch))

    async def send_tool_result(
        self, generation: int, call_id: str, name: str, result: Mapping[str, Any], how: Reply
    ) -> bool:
        """Deliver a result on the connection that asked for it; False if that one is gone."""
        if generation != self.generation or self.state is not LinkState.READY:
            return False
        if how is not Reply.SILENT:  # before the await, like in _deliver
            self.activity.expect_answer()
        try:
            await self._backend.send_tool_result(call_id, name, result, how)
        except Exception:
            log.info("tool result send failed; reconnecting", exc_info=True)
            self._broken()
            return False
        self._last_input = self._clock()
        return True

    async def _send(self, item: Pending) -> None:
        if self.state is LinkState.READY:
            try:
                await self._deliver(item)
                return
            except Exception:
                log.info("send failed; reconnecting", exc_info=True)
                self._broken()
        self.cold = True
        self.buffer.add(item)

    async def _deliver(self, item: Pending) -> None:
        if item.wants_answer:
            # Before the await: the reply can arrive while the send is still finishing.
            self.activity.expect_answer()
        await item.send_to(self._backend)
        if item.kind == "text":  # what is spoken comes back as HeardText
            self._recap.add("User", item.text)
        self._last_input = self._clock()

    def _broken(self) -> None:
        self.state = LinkState.CONNECTING
        self._request("dropped", -math.inf)

    def _request(self, reason: str, deadline: float) -> None:
        if self._plan is None or deadline < self._plan[1]:
            self._plan = (reason, deadline)
        self._plan_event.set()

    # --- connection loop -------------------------------------------------------------------

    async def _supervise(self) -> None:
        reason = "start"
        while True:
            # Cleared before connecting, not after: a request made meanwhile (a fresh start, a new
            # compression setting) came too late for this connection and needs the next one.
            self._plan = None
            self._plan_event.clear()
            if not await self._connect(reason):
                self.state = LinkState.OFFLINE
                self._queue.put_nowait(Disconnected("offline", self.busy))
                self._revive.clear()
                await self._revive.wait()
                reason = "revive"
                continue
            reason = await self._serve()
            mid_turn = self.busy
            self.state = LinkState.CONNECTING
            self.activity.connection_lost()
            await self._backend.close()
            self._queue.put_nowait(Disconnected(reason, mid_turn))

    async def _connect(self, reason: str) -> bool:
        self.state = LinkState.CONNECTING
        delays, refused = self._settings.backoff_s, 0
        for attempt in range(len(delays) + 1):
            # The last try starts fresh: a handle the server rejects must not keep Jarvis offline.
            last_try = attempt == len(delays) and attempt > 0
            handle = None if last_try or self._fresh or refused > 1 else self.handle
            started, ok = self._clock(), False
            try:
                await self._backend.connect(handle)
                if handle is None:
                    self.handle = None  # the server knows nothing of what was said
                    fresh, self._fresh = self._fresh, False  # first: it can be asked for again
                    await self._recap.tell(self._backend, wanted=not fresh)
                self.generation += 1
                self.activity.connection_lost()  # nothing from the old connection carries over
                self._last_input = self._clock()
                self._queue.put_nowait(Connected(self.generation, handle is not None, reason))
                await self.buffer.replay(self._deliver)
                self.state = LinkState.READY
                ok = True
            except Exception as exc:
                refused += isinstance(exc, ResumeRefusedError)
                log.warning("connect failed (%s, try %d)", reason, attempt + 1, exc_info=True)
            took_ms = round((self._clock() - started) * 1000, 1)
            self.attempts.append(ConnectAttempt(reason, handle is not None, took_ms, ok))
            if ok:
                return True
            await self._backend.close()
            if attempt < len(delays):
                await asyncio.sleep(delays[attempt])
        return False

    async def _serve(self) -> str:
        """Run one connection until something wants a reconnect; return what did."""
        pump = asyncio.create_task(self._pump(), name="voice-pump")
        watchers = {
            asyncio.create_task(self._planned(), name="voice-planned"),
            asyncio.create_task(self._idle_watch(), name="voice-idle"),
        }
        try:
            done, _ = await asyncio.wait({pump, *watchers}, return_when=asyncio.FIRST_COMPLETED)
        except BaseException:
            pump.cancel()
            raise
        finally:
            for task in watchers:
                task.cancel()
        if pump in done:
            return "dropped"
        # Prefer a planned reason (goAway, request) over idleness when both fired together.
        reasons = sorted((t.result() for t in watchers if t in done), key=lambda r: r == "idle")
        self.state = LinkState.CONNECTING  # input from here on waits for the next connection
        await self._backend.close()  # ends the stream; the pump forwards what already arrived
        await pump
        return reasons[0]

    async def _pump(self) -> None:
        try:
            async for event in self._backend.events():
                self._observe(event)
        except Exception:
            log.warning("voice event stream failed", exc_info=True)

    def _observe(self, event: VoiceEvent) -> None:
        if isinstance(event, ResumptionHandle):
            if event.resumable and event.handle:
                self.handle = event.handle
            return
        if isinstance(event, GoAway):
            self._request("go_away", self._clock() + event.seconds_left)
            return
        self.activity.observe(event)
        self._recap.observe(event)
        self._queue.put_nowait(event)

    async def _planned(self) -> str:
        await self._plan_event.wait()
        margin = self._settings.go_away_margin_s
        while self._plan is not None:
            reason, deadline = self._plan
            if not self.busy or self._clock() >= deadline - margin:
                return reason
            await asyncio.sleep(self._settings.poll_s)
        return "request"

    async def _idle_watch(self) -> str:
        while True:
            remaining = self._last_input + self._settings.idle_recycle_s - self._clock()
            if remaining <= 0 and not self.busy:
                return "idle"
            await asyncio.sleep(remaining if remaining > 0 else self._settings.poll_s)
