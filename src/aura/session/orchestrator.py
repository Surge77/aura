"""The session orchestrator: one conversation, its turns and its states.

    idle ─begin_turn─▶ listening ─end_turn─▶ thinking ─first audio─▶ speaking
      ▲                                         │ tool calls pending        │
      └───────────── turn complete, nothing pending ◀──────────────────────┘

The hotkey and the audio layer call `begin_turn`, `send_audio`, `voice_onset` and `end_turn`; the
task suite calls `ask`. Server events arrive through the `Link`.

Barge-in is two-stage (ADR-0015): a local voice onset over playback only ducks it, and playback is
flushed once the server confirms the user is talking (`interrupted`, or a transcript of their
words). Without a confirmation the volume comes back after `duck_hold_s`.
"""

from __future__ import annotations

import asyncio
import logging
import math
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

from aura.policy import Policy
from aura.session.dispatch import TOOL_TIMEOUT_S, ToolDispatcher
from aura.session.events import Connected, Disconnected, LinkEvent, LinkSettings
from aura.session.link import Link
from aura.session.quota import FREE_TIER_TOKENS_PER_MINUTE, QuotaMeter
from aura.tools.base import ToolRegistry
from aura.voice.base import (
    AudioOut,
    HeardText,
    Interrupted,
    SaidText,
    ToolCall,
    ToolCallCancelled,
    TurnComplete,
    Usage,
    VoiceBackend,
)

log = logging.getLogger(__name__)


class State(StrEnum):
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"


class Speaker(Protocol):
    """Playback of the model's 24 kHz speech (aura.audio, M1 part 3)."""

    @property
    def playing(self) -> bool: ...

    def play(self, pcm: bytes) -> None: ...

    def flush(self) -> None: ...

    def duck(self) -> None: ...

    def unduck(self) -> None: ...


class Observer(Protocol):
    """What a HUD or console shows."""

    def on_state(self, state: State) -> None: ...

    def on_caption(self, who: str, text: str) -> None: ...  # who: "user" | "aura"

    def on_notice(self, text: str) -> None: ...


class QuietObserver:
    def on_state(self, state: State) -> None:
        pass

    def on_caption(self, who: str, text: str) -> None:
        pass

    def on_notice(self, text: str) -> None:
        pass


@dataclass(frozen=True)
class SessionSettings:
    duck_hold_s: float = 1.5  # spike C: `interrupted` came 554-1181 ms after the user's onset
    quota_per_minute: int = FREE_TIER_TOKENS_PER_MINUTE
    pressure_fraction: float = 0.8  # ADR-0017: above this, compress harder
    pressure_trigger_tokens: int = 12_000
    tool_timeout_s: float = TOOL_TIMEOUT_S


class Session:
    def __init__(
        self,
        backend: VoiceBackend,
        registry: ToolRegistry,
        policy: Policy,
        speaker: Speaker,
        *,
        observer: Observer | None = None,
        settings: SessionSettings | None = None,
        link_settings: LinkSettings | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.settings = settings or SessionSettings()
        self._speaker = speaker
        self._observer = observer or QuietObserver()
        self.dispatcher = ToolDispatcher(
            registry, policy, self._deliver_result, timeout_s=self.settings.tool_timeout_s
        )
        self.link = Link(
            backend, link_settings, busy=lambda: bool(self.dispatcher.pending), clock=clock
        )
        self.quota = QuotaMeter(self.settings.quota_per_minute, clock=clock)
        self.state = State.IDLE
        self._last_prompt_tokens = 0
        self._pressure_applied = False
        self._muted = False  # drop the rest of a model turn the user cut off with the hotkey
        self._duck_timer: asyncio.TimerHandle | None = None
        self._consumer: asyncio.Task[None] | None = None

    async def start(self) -> None:
        """Connect ahead of the user (ADR-0014) and start handling server events."""
        self.link.start()
        if self._consumer is None:
            self._consumer = asyncio.create_task(self._consume(), name="session")

    async def close(self) -> None:
        self._cancel_duck()
        await self.dispatcher.aclose()
        await self.link.close()  # ends the event stream, so the consumer returns
        if self._consumer is not None:
            await self._consumer
            self._consumer = None

    # --- the user's side -------------------------------------------------------------------

    def begin_turn(self) -> bool:
        """The talk key was pressed. False if the per-minute quota cannot cover another turn."""
        if not self.quota.can_afford(self._last_prompt_tokens):
            wait = math.ceil(self.quota.seconds_until_affordable(self._last_prompt_tokens))
            self._observer.on_notice(f"Free-tier limit reached; ready again in {wait} s.")
            return False
        if self._speaker.playing:  # the key is an explicit interruption
            self._speaker.flush()
            self._muted = self.link.generating
        self._new_turn()
        self.link.cold = False
        self.link.ensure_ready()
        self._set(State.LISTENING)
        return True

    async def send_audio(self, pcm: bytes) -> None:
        await self.link.send_audio(pcm)

    async def end_turn(self) -> None:
        """Local voice detection decided the user finished (ADR-0013)."""
        await self.link.end_turn()
        if self.state is State.LISTENING:
            self._set(State.THINKING)

    async def ask(self, text: str) -> bool:
        """A whole user turn as text (the task suite, ADR-0009)."""
        if not self.begin_turn():
            return False
        await self.link.send_text(text)
        self._set(State.THINKING)
        return True

    def voice_onset(self) -> None:
        """The local detector heard the user start talking."""
        if self._speaker.playing:
            self._speaker.duck()  # maybe a cough: wait for the server to agree before flushing
            self._cancel_duck()
            loop = asyncio.get_running_loop()
            self._duck_timer = loop.call_later(self.settings.duck_hold_s, self._restore_volume)
        else:
            self._new_turn()
            self._set(State.LISTENING)

    # --- the server's side -----------------------------------------------------------------

    async def _consume(self) -> None:
        async for event in self.link.events():
            try:
                self._handle(event)
            except Exception:  # one bad event must not end the session
                log.exception("failed to handle %r", type(event).__name__)

    def _handle(self, event: LinkEvent) -> None:
        match event:
            case AudioOut(pcm=pcm):
                if self._muted:
                    return
                self._speaker.play(pcm)
                if self.state is not State.LISTENING:
                    self._set(State.SPEAKING)
            case SaidText(text=text):
                self._observer.on_caption("aura", text)
            case HeardText(text=text):
                self._observer.on_caption("user", text)
                if self._duck_timer is not None:  # words, not a cough: the user has the floor
                    self._yield_floor()
            case ToolCall():
                self.dispatcher.submit(event, self.link.generation)
                if self.state in (State.IDLE, State.LISTENING):
                    self._set(State.THINKING)
            case ToolCallCancelled(call_ids=ids):
                self.dispatcher.withdraw(ids)
            case Interrupted():
                self._muted = False
                self._yield_floor()
            case TurnComplete():
                self._muted = False
                if self.state is not State.LISTENING:
                    self._set(State.THINKING if self.dispatcher.pending else State.IDLE)
            case Usage():
                self._on_usage(event)
            case Disconnected(reason=reason):
                self._on_disconnect(reason)
            case Connected(generation=generation, resumed=resumed, reason=reason):
                log.info("connected #%d (%s, resumed=%s)", generation, reason, resumed)
            case _:
                pass

    def _yield_floor(self) -> None:
        self._cancel_duck()
        self._speaker.flush()
        self._speaker.unduck()
        self._new_turn()
        self._set(State.LISTENING)

    def _on_usage(self, usage: Usage) -> None:
        self.quota.record(usage.total)
        self._last_prompt_tokens = usage.prompt_tokens
        if not self._pressure_applied and self.quota.fraction() >= self.settings.pressure_fraction:
            self._pressure_applied = True
            log.warning("quota at %.0f%%; compressing harder", self.quota.fraction() * 100)
            self.link.set_compression_trigger(self.settings.pressure_trigger_tokens)
            self.link.recycle("compression")  # applies from the next connection

    def _on_disconnect(self, reason: str) -> None:
        if reason == "offline":
            self._observer.on_notice("Cannot reach the voice service. Press the talk key to retry.")
        if self.state in (State.THINKING, State.SPEAKING):
            self._new_turn()  # results bound to the old connection can no longer be delivered
            self._set(State.IDLE)

    # --- helpers ---------------------------------------------------------------------------

    def _new_turn(self) -> None:
        abandoned = self.dispatcher.abandon_all()
        if abandoned:
            log.info("new turn: abandoned %d pending tool call(s)", abandoned)

    def _set(self, state: State) -> None:
        if state is not self.state:
            self.state = state
            self._observer.on_state(state)

    def _restore_volume(self) -> None:
        self._duck_timer = None
        self._speaker.unduck()

    def _cancel_duck(self) -> None:
        if self._duck_timer is not None:
            self._duck_timer.cancel()
            self._duck_timer = None

    async def _deliver_result(
        self, generation: int, call_id: str, name: str, result: Mapping[str, Any], silent: bool
    ) -> bool:
        return await self.link.send_tool_result(generation, call_id, name, result, silent)
