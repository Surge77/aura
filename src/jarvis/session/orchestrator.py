"""The session orchestrator: one conversation, its turns and its states.

    idle ─begin_turn─▶ listening ─end_turn─▶ thinking ─first audio─▶ speaking
      ▲                                         │ tool calls pending        │
      └───────────── turn complete, nothing pending ◀──────────────────────┘

The hotkey and the audio layer call it, the task suite uses `ask`, and the `Link` brings events.

Barge-in is two-stage (ADR-0015, ADR-0022): a local voice onset over playback only ducks it, and
playback is flushed once the voice detector confirms it was the user, not Jarvis's echo. A dismissed
onset, or none confirmed within `duck_hold_s`, brings the volume back. What the user said goes to
the server whole, once they have finished (ADR-0023).
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable

from jarvis.gate import Gate
from jarvis.session.budget import Budget
from jarvis.session.dispatch import ToolDispatcher
from jarvis.session.ducking import Ducker
from jarvis.session.events import Connected, Disconnected, LinkEvent, LinkSettings
from jarvis.session.interruption import Interruption
from jarvis.session.link import Link
from jarvis.session.ports import Observer, Onset, QuietObserver, Speaker, State
from jarvis.session.second_try import SecondTry
from jarvis.session.settings import SessionSettings
from jarvis.session.sight import Sight
from jarvis.tools.base import ToolRegistry
from jarvis.voice.base import (
    AudioOut,
    HeardText,
    Interrupted,
    OverQuota,
    Picture,
    SaidText,
    ToolCall,
    ToolCallCancelled,
    TurnComplete,
    Usage,
    VoiceBackend,
)

log = logging.getLogger(__name__)


class Session:
    def __init__(
        self,
        backend: VoiceBackend,
        registry: ToolRegistry,
        gate: Gate,
        speaker: Speaker,
        *,
        observer: Observer | None = None,
        settings: SessionSettings | None = None,
        link_settings: LinkSettings | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.settings = settings = settings or SessionSettings()
        self._speaker = speaker
        self._ducker = Ducker(speaker, self.settings.duck_hold_s)
        self._observer = observer or QuietObserver()
        self.understood = 0  # turns of the user's the server made out words in
        self.link = Link(backend, link_settings, busy=self._occupied, clock=clock)
        self.sight = Sight(self.link, lambda: self.understood)
        send, saw = self.link.send_tool_result, self.sight.in_play
        self.dispatcher = ToolDispatcher(
            registry, gate, send, saw_screen=saw, timeout_s=self.settings.tool_timeout_s
        )
        self.budget = Budget(self.link, self._observer, self.settings, clock)
        self._interruption = Interruption(self.link, self._mute_old_answer, self.sight, settings)
        self.second_try = SecondTry(self.link, self.budget.admit, lambda: self._user_talking)
        self.state = State.IDLE
        self._muted = False  # drop the rest of an answer the user cut off
        self._user_talking = False  # between the local detector's onset and end of speech
        self._consumer: asyncio.Task[None] | None = None

    async def start(self) -> None:
        """Connect ahead of the user (ADR-0014) and start handling server events."""
        self.link.start()
        if self._consumer is None:
            self._consumer = asyncio.create_task(self._consume(), name="session")

    async def close(self) -> None:
        self._ducker.cancel()
        await self._interruption.aclose()
        await self.second_try.aclose()
        await self.dispatcher.aclose()
        await self.link.close()  # ends the event stream, so the consumer returns
        if self._consumer is not None:
            await self._consumer
            self._consumer = None

    # --- the user's side -------------------------------------------------------------------

    def begin_turn(self) -> bool:
        """The talk key was pressed. False if the per-minute quota cannot cover another turn."""
        self._silence()  # the key is an interruption even when the quota says no
        if not self.budget.admit():
            self._set(State.IDLE)
            return False
        self._listen()
        return True

    async def send_audio(self, pcm: bytes) -> None:
        if not self.budget.refused:
            self.second_try.record(pcm)
            await self.link.send_audio(pcm, self.sight.goes_out(self.sight.take()))

    async def end_turn(self) -> None:
        """Local voice detection decided the user finished (ADR-0013)."""
        self._user_talking = False
        self.sight.discard()
        if self.budget.refused:
            return
        if self.state is State.LISTENING:
            self._set(State.THINKING)
        await self.link.end_turn()
        self.second_try.turn_ended()

    def finish_barge_in(self, pcm: bytes) -> None:
        """The user finished what they said over Jarvis: all of it, as one turn."""
        if not self.budget.admit():  # they stopped Jarvis, but it cannot answer them
            self.hush()
            return
        self._user_talking = False
        self._interruption.finish(pcm)
        self.sight.discard()
        if self.state is State.LISTENING:
            self._set(State.THINKING)

    async def ask(self, text: str, picture: Picture | None = None) -> bool:
        """A whole user turn as text (the task suite, ADR-0009)."""
        if not self.begin_turn():
            return False
        await self.link.send_text(text, self.sight.goes_out(picture, typed=True))
        self._set(State.THINKING)
        return True

    def hush(self) -> None:
        """Stop talking and listening, and drop whatever the last turn was still doing."""
        self._silence()
        self.link.activity.write_off()
        if self.link.activity.user_talking:  # the microphone went away in mid-sentence
            self.link.activity.user_finishes()
            self.link.recycle("unfinished turn")  # or the next question would be added to it
        self._set(State.IDLE)

    @property
    def busy(self) -> bool:
        """Is anyone mid-turn, or an answer still expected?"""
        return self.link.busy

    def playback_drained(self) -> None:
        """The speaker finished everything it had. Between chunks of one answer that is a gap."""
        if self.state is State.SPEAKING and not self.link.generating:
            self._set(self._at_rest())

    def voice_onset(self, *, sure: bool = True) -> Onset:
        """The local detector heard somebody start talking. `sure`: it is the user.

        Over playback the quota is not checked: letting the user stop Jarvis comes first.
        """
        self._user_talking = True
        if self._speaker.playing or self.state in (State.SPEAKING, State.THINKING):
            self._ducker.duck()  # maybe echo, a cough, the room: wait for the detector to confirm
            return Onset.OVER_JARVIS
        if not sure:
            return Onset.UNSURE
        if not self.budget.admit():
            return Onset.REFUSED
        self.sight.next_turn()
        self.dispatcher.abandon_unasked()
        self._listen()
        return Onset.TURN

    def confirm_barge_in(self) -> None:
        """The user's: they take the floor, and the answer still streaming in is dropped."""
        self.sight.next_turn()
        self.second_try.drop()
        self._interruption.begin(self._speaker.unplayed)
        self._yield_floor()
        self.budget.refused = False

    def dismiss_barge_in(self) -> None:
        """It was not the user: Jarvis carries on at full volume."""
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
        cut_off = self._muted or self._interruption.open  # the rest of an answer nobody wants
        self.second_try.observe(event, cut_off=cut_off)
        match event:
            case AudioOut() | SaidText() | ToolCall() if cut_off:
                if isinstance(event, ToolCall):
                    self.dispatcher.submit(event, self.link.generation, abandoned=True)
            case AudioOut(pcm=pcm):
                if self._user_talking and not self._ducker.active:
                    self._ducker.duck()  # it answers half a sentence: the user went on talking
                self._speaker.play(pcm)
                self._interruption.voiced += len(pcm)
                if self.state is not State.LISTENING:
                    self._set(State.SPEAKING)
            case SaidText(text=text):
                self._interruption.said += text
                self._observer.on_caption("jarvis", text)
            case HeardText(text=text):
                self.understood += 1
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
                self.dispatcher.turn_over()
                self._muted = False
                if self.state is not State.LISTENING:
                    self._set(self._at_rest())
            case Usage() | OverQuota():
                self.budget.record(event)
            case Disconnected(reason=reason):
                self._on_disconnect(reason)
            case Connected(generation=generation, resumed=resumed, reason=reason):
                log.info("connected #%d (%s, resumed=%s)", generation, reason, resumed)
                if not resumed:
                    self.budget.new_conversation()
            case _:
                pass

    def _yield_floor(self) -> None:
        self._speaker.flush()
        self._ducker.restore()
        # The server's `interrupted` follows a confirmed barge-in: it must not reopen a turn the
        # user has finished since. A barge-in confirmed while Jarvis was thinking is still talking.
        finished = self.state is State.THINKING and not self._user_talking
        self.dispatcher.abandon_unasked()
        self._set(State.THINKING if finished else State.LISTENING)

    def _on_disconnect(self, reason: str) -> None:
        self._muted = False  # the answer being dropped ended with its connection
        if reason == "offline":
            self._observer.on_notice("Cannot reach the voice service. Press the talk key to retry.")
        self.dispatcher.abandon_all()  # results bound to the old connection cannot be delivered
        if self.state in (State.THINKING, State.SPEAKING):
            self.second_try.drop()
            self._set(State.IDLE)

    def _listen(self) -> None:
        self.link.cold = False
        self._interruption.forget_answer()
        self.link.ensure_ready()
        self._set(State.LISTENING)

    def _silence(self) -> None:
        if self._speaker.playing:
            self._speaker.flush()
        self._ducker.restore()
        self._user_talking = False
        self.sight.drop()
        self._interruption.drop()
        self.second_try.drop()
        self._mute_old_answer()  # even with nothing queued yet: more may be coming
        self.dispatcher.abandon_all()

    def _mute_old_answer(self) -> None:
        self._muted = self.link.generating  # until interrupted or complete

    def _at_rest(self) -> State:
        """The state once the model's turn is over: what the user still hears or waits for."""
        if self._speaker.playing:
            return State.SPEAKING
        return State.THINKING if self._occupied() or self.link.activity.owed else State.IDLE

    def _occupied(self) -> bool:
        """Something is under way that the link cannot see."""
        return bool(self.dispatcher.pending) or self._interruption.open

    def _set(self, state: State) -> None:
        if state is not self.state:
            self.state = state
            self._observer.on_state(state)
