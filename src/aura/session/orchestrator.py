"""The session orchestrator: one conversation, its turns and its states.

    idle ─begin_turn─▶ listening ─end_turn─▶ thinking ─first audio─▶ speaking
      ▲                                         │ tool calls pending        │
      └───────────── turn complete, nothing pending ◀──────────────────────┘

The hotkey and the audio layer call `begin_turn`, `send_audio`, `voice_onset` and `end_turn`; the
task suite calls `ask`. Server events arrive through the `Link`.

Barge-in is two-stage (ADR-0015, ADR-0022): a local voice onset over playback only ducks it, and
playback is flushed once the voice detector confirms the speech is the user's, not AURA's echo.
A dismissed onset, or none confirmed within `duck_hold_s`, brings the volume back.
"""

from __future__ import annotations

import asyncio
import logging
import math
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from aura.policy import Policy
from aura.session.dispatch import TOOL_TIMEOUT_S, ToolDispatcher
from aura.session.ducking import Ducker
from aura.session.events import Connected, Disconnected, LinkEvent, LinkSettings
from aura.session.link import Link
from aura.session.ports import Observer, Onset, QuietObserver, Speaker, State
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


@dataclass(frozen=True)
class SessionSettings:
    duck_hold_s: float = 1.5  # a backstop: the detector confirms or dismisses within ~0.6 s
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
        self._ducker = Ducker(speaker, self.settings.duck_hold_s)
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
        self._refused = False  # the quota turned this user turn down: send none of it
        self._user_talking = False  # between the local detector's onset and end of speech
        self._consumer: asyncio.Task[None] | None = None

    async def start(self) -> None:
        """Connect ahead of the user (ADR-0014) and start handling server events."""
        self.link.start()
        if self._consumer is None:
            self._consumer = asyncio.create_task(self._consume(), name="session")

    async def close(self) -> None:
        self._ducker.cancel()
        await self.dispatcher.aclose()
        await self.link.close()  # ends the event stream, so the consumer returns
        if self._consumer is not None:
            await self._consumer
            self._consumer = None

    # --- the user's side -------------------------------------------------------------------

    def begin_turn(self) -> bool:
        """The talk key was pressed. False if the per-minute quota cannot cover another turn."""
        self._silence()  # the key is an interruption even when the quota says no
        if not self._admit():
            self._set(State.IDLE)
            return False
        self._listen()
        return True

    async def send_audio(self, pcm: bytes) -> None:
        if not self._refused:
            await self.link.send_audio(pcm)

    async def end_turn(self) -> None:
        """Local voice detection decided the user finished (ADR-0013)."""
        self._user_talking = False
        if self._refused:
            return
        if self.state is State.LISTENING:
            self._set(State.THINKING)
        await self.link.end_turn()

    async def ask(self, text: str) -> bool:
        """A whole user turn as text (the task suite, ADR-0009)."""
        if not self.begin_turn():
            return False
        await self.link.send_text(text)
        self._set(State.THINKING)
        return True

    def hush(self) -> None:
        """Stop talking and listening, and drop whatever the last turn was still doing."""
        self._silence()
        self._set(State.IDLE)

    @property
    def busy(self) -> bool:
        """Is anyone mid-turn, or an answer still expected?"""
        return self.link.busy

    def playback_drained(self) -> None:
        """The speaker finished everything it had. Between chunks of one answer that is a gap."""
        if self.state is State.SPEAKING and not self.link.generating:
            self._set(self._at_rest())

    def voice_onset(self) -> Onset:
        """The local detector heard the user start talking.

        Over playback the quota is not checked: letting the user stop AURA comes first.
        """
        self._user_talking = True
        if self._speaker.playing or self.state in (State.SPEAKING, State.THINKING):
            self._ducker.duck()  # maybe echo, a cough, the room: wait for the detector to confirm
            return Onset.OVER_AURA
        if not self._admit():
            return Onset.REFUSED
        self._new_turn()
        self._listen()
        return Onset.TURN

    def confirm_barge_in(self) -> None:
        """The user's: they take the floor, and the answer still streaming in is dropped."""
        self._yield_floor()
        self._refused, self._muted = False, self.link.generating  # until interrupted or complete

    def dismiss_barge_in(self) -> None:
        """It was not the user: AURA carries on at full volume."""
        self._user_talking = False
        self._ducker.restore()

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
                if self._user_talking and not self._ducker.active:
                    self._ducker.duck()  # it answers half a sentence: the user went on talking
                self._speaker.play(pcm)
                if self.state is not State.LISTENING:
                    self._set(State.SPEAKING)
            case SaidText(text=text):
                self._observer.on_caption("aura", text)
            case HeardText(text=text):
                self._observer.on_caption("user", text)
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
                    self._set(self._at_rest())
            case Usage():
                self._on_usage(event)
            case Disconnected(reason=reason):
                self._on_disconnect(reason)
            case Connected(generation=generation, resumed=resumed, reason=reason):
                log.info("connected #%d (%s, resumed=%s)", generation, reason, resumed)
                if not resumed:
                    self._last_prompt_tokens = 0  # a new conversation has no history to bill
            case _:
                pass

    def _yield_floor(self) -> None:
        self._speaker.flush()
        self._ducker.restore()
        # The server's `interrupted` follows a confirmed barge-in: it must not reopen a turn the
        # user has finished since. A barge-in confirmed while AURA was thinking is still talking.
        finished = self.state is State.THINKING and not self._user_talking
        self._new_turn()
        self._set(State.THINKING if finished else State.LISTENING)

    def _on_usage(self, usage: Usage) -> None:
        self.quota.record(usage.total)
        self._last_prompt_tokens = usage.prompt_tokens
        if not self._pressure_applied and self.quota.fraction() >= self.settings.pressure_fraction:
            self._pressure_applied = True
            log.warning("quota at %.0f%%; compressing harder", self.quota.fraction() * 100)
            self.link.set_compression_trigger(self.settings.pressure_trigger_tokens)
            self.link.recycle("compression")  # applies from the next connection

    def _on_disconnect(self, reason: str) -> None:
        self._muted = False  # the answer being dropped ended with its connection
        if reason == "offline":
            self._observer.on_notice("Cannot reach the voice service. Press the talk key to retry.")
        if self.state in (State.THINKING, State.SPEAKING):
            self._new_turn()  # results bound to the old connection can no longer be delivered
            self._set(State.IDLE)

    # --- helpers ---------------------------------------------------------------------------

    def _listen(self) -> None:
        self.link.cold = False
        self.link.ensure_ready()
        self._set(State.LISTENING)

    def _silence(self) -> None:
        if self._speaker.playing:
            self._speaker.flush()
        self._ducker.restore()
        self._user_talking = False
        self._muted = self.link.generating  # even with nothing queued yet: more may be coming
        self._new_turn()

    def _admit(self) -> bool:
        """Can the per-minute quota cover another turn (ADR-0017)? If not, tell the user."""
        wait = self.quota.seconds_until_affordable(self._last_prompt_tokens)
        self._refused = wait > 0
        if math.isinf(wait):  # waiting cannot help: the history alone is over the limit
            self._observer.on_notice(
                "This conversation outgrew the free-tier limit. Starting a new one; ask again."
            )
            self.link.recycle("outgrown", fresh=True)
            self.link.ensure_ready()
        elif self._refused:
            self._observer.on_notice(
                f"Free-tier limit reached; ready again in {math.ceil(wait)} s."
            )
        return not self._refused

    def _new_turn(self) -> None:
        abandoned = self.dispatcher.abandon_all()
        if abandoned:
            log.info("new turn: abandoned %d pending tool call(s)", abandoned)

    def _at_rest(self) -> State:
        """The state once the model's turn is over: what the user still hears or waits for."""
        if self._speaker.playing:
            return State.SPEAKING
        owed = self.dispatcher.pending or self.link.activity.owed
        return State.THINKING if owed else State.IDLE

    def _set(self, state: State) -> None:
        if state is not self.state:
            self.state = state
            self._observer.on_state(state)

    async def _deliver_result(
        self, generation: int, call_id: str, name: str, result: Mapping[str, Any], silent: bool
    ) -> bool:
        return await self.link.send_tool_result(generation, call_id, name, result, silent)
