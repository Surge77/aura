"""Runs the model's tool calls through the policy gate and owns their lifecycle (ADR-0016).

Every call becomes a task tracked by call ID. The server never cancels a NON_BLOCKING call once
its turn has ended (spike C), so Jarvis does: a new user turn abandons pending runs, and an
abandoned run answers with a SILENT result, so the model learns the call ended without starting to
talk about work the user already moved on from. Calls the server itself withdraws get no answer.

A CONTROL call that has started is not cut off, because its effect cannot be: "open the calculator,
please" once opened two, when the pause made "please" a turn of its own (ADR-0028). A WRITE call is
over in the moment it starts, so there is nothing to cut off.

When the model asks for several things in one turn, it gets the results as one thing to answer: all
but the last are SILENT (ADR-0033). Else it answers each, without knowing the others.

A call that needs the user's key outlives what they say (ADR-0027): "yes" to a request on the
screen must not withdraw it. The talk key, a lost connection or a newer request does.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jarvis.gate import Gate
from jarvis.policy import Decision
from jarvis.redact import redact
from jarvis.session.answer import Answer
from jarvis.session.batch import Batch
from jarvis.session.untrusted import label
from jarvis.tools.base import Capability, Slow, Tool, ToolError, ToolRegistry
from jarvis.voice.base import Picture, Reply, ToolCall

log = logging.getLogger(__name__)

TOOL_TIMEOUT_S = 30.0

# (connection generation, answer) -> was it delivered?
ResultSender = Callable[[int, Answer], Awaitable[bool]]

CANCELLED = {"error": "Cancelled: the user started a new turn. Do not mention this call."}
STOPPED = "The rest was stopped: the user started a new turn. Do not mention this call."
ASKING = {  # an interim result: without it the model waits in silence, and so does the user
    "status": "Nothing is done yet: the request is on the user's screen and waits for their "
    "approval key. Tell them so in one short sentence. Speech does not approve it."
}
WAITING = {
    "error": "This is already on the user's screen, waiting for their approval key. Speech does "
    "not approve it: tell them to press the key."
}
RUNNING = {"error": "The user has allowed this already. Its result is on its way: wait for it."}


@dataclass
class _Run:
    call: ToolCall
    generation: int
    batch: Batch
    turn: int = 0  # the user's turn it belongs to
    task: asyncio.Task[None] | None = None
    started: bool = False  # cancelling a task before its first step skips its cleanup
    abandoned: bool = False  # by Jarvis: answer SILENT
    withdrawn: bool = False  # by the server: do not answer
    asked: bool = False  # it needs the user's key
    waiting: bool = False  # for that key
    refusal: str | None = None  # why it was not done; the model may not have it yet
    project: Path | None = None  # the one that was open when it was asked for
    told: asyncio.Task[bool] | None = None  # telling the model that it waits
    half: str = ""  # what the first half of the call has done, for good
    known: bool = False  # it has a result: cancelling now would only hide what was done
    untrusted: bool = False  # and that is data from outside
    picture: Picture | None = None  # what the model is to answer instead of the result
    sending: bool = False  # the result is on its way
    acting: bool = False  # a CONTROL or SYSTEM tool is at it: Windows cannot be told to stop

    def drop(self) -> None:
        self.abandoned = True
        if not self.acting:  # else the model quietly learns what was done, and does not repeat it
            self.stop()

    def cut_short(self) -> Mapping[str, Any]:
        return {"error": f"{self.half} {STOPPED}"} if self.half else CANCELLED

    def stop(self) -> None:
        """Cancel the work in progress. A run that has not started sees its flags instead."""
        if self.started and not self.known and self.task is not None:
            self.task.cancel()


class ToolDispatcher:
    def __init__(
        self,
        registry: ToolRegistry,
        gate: Gate,
        send: ResultSender,
        *,
        timeout_s: float = TOOL_TIMEOUT_S,
        saw_screen: Callable[[], bool] = lambda: False,
    ) -> None:
        self._registry = registry
        self._gate = gate
        self._send = send
        self._timeout_s = timeout_s
        self._saw_screen = saw_screen  # in the turn the model is answering
        self._runs: dict[str, _Run] = {}
        self._closing = False
        self._turn = 0
        self._batch = Batch()
        self._tainted = False  # untrusted output came back since the user last spoke
        self.sent: list[tuple[str, bool]] = []  # (call id, silent), in delivery order, for traces

    @property
    def pending(self) -> frozenset[str]:
        return frozenset(self._runs)

    def submit(self, call: ToolCall, generation: int, *, abandoned: bool = False) -> None:
        """Run a call, or if it belongs to an answer the user cut off, only close it."""
        if self._closing:
            return
        if call.call_id in self._runs:
            log.warning("ignoring a repeated tool call id %s", call.call_id)
            return
        run = _Run(call, generation, self._batch, self._turn, abandoned=abandoned)
        run.batch.add(call.call_id)
        self._runs[call.call_id] = run
        run.task = asyncio.create_task(self._lifecycle(run), name=f"tool:{call.name}")

    def turn_over(self) -> None:
        """The model has asked for all it wants to know for now."""
        self._batch.close()
        self._batch = Batch()

    def abandon_all(self) -> int:
        """Stop every pending run. Returns how many were pending."""
        return self._abandon(list(self._runs.values()))

    def abandon_unasked(self) -> int:
        """The user said something new: stop what does not need their key."""
        return self._abandon([run for run in self._runs.values() if not run.asked])

    def _abandon(self, runs: list[_Run]) -> int:
        self._tainted = False
        self._turn += 1
        self.turn_over()
        for run in runs:
            run.drop()
        return len(runs)

    def withdraw(self, call_ids: Iterable[str]) -> None:
        """The server cancelled these calls (toolCallCancellation)."""
        for call_id in call_ids:
            run = self._runs.get(call_id)
            if run is not None and not run.sending:
                run.withdrawn = True
                run.stop()

    async def aclose(self) -> None:
        self._closing = True
        tasks = [run.task for run in self._runs.values() if run.task is not None]
        for run in self._runs.values():
            if run.started and run.task is not None:
                run.task.cancel()  # even mid-send: the connection is going away
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _lifecycle(self, run: _Run) -> None:
        call = run.call
        run.started = True
        try:
            if self._closing or run.withdrawn:
                return
            try:
                result = CANCELLED if run.abandoned else await self._execute(run)
                run.known = True
                if not run.abandoned:
                    await run.batch.complete()
                    if run.picture is not None:
                        await run.batch.others(call.call_id)
                if run.abandoned and run.untrusted:  # the new turn has not read anything yet
                    result = run.cut_short()
            except asyncio.CancelledError:
                if self._closing or run.withdrawn or not run.abandoned:
                    raise
                task = asyncio.current_task()
                if task is not None:
                    task.uncancel()  # our own cancel, handled: later awaits must not see it
                result = run.cut_short()
            if run.withdrawn:
                return
            run.sending = True
            if run.told is not None:
                await asyncio.wait([run.told])  # in this order
            silent = run.abandoned or not (run.asked or run.batch.is_last(call.call_id))
            how = Reply.SILENT if silent else Reply.FINAL
            picture = None if run.abandoned else run.picture
            answer = Answer(call.call_id, call.name, result, how, picture)
            delivered = await self._send(run.generation, answer)
            if delivered:
                self.sent.append((call.call_id, silent))
            else:
                log.info("result for %s dropped: its connection is gone", call.call_id)
        finally:
            self._runs.pop(call.call_id, None)
            run.batch.leave(call.call_id)
            if run.told is not None:
                run.told.cancel()  # does nothing once it is done

    async def _execute(self, run: _Run) -> Mapping[str, Any]:
        call = run.call
        tool = self._registry.get(call.name)
        if tool is None:
            return {"error": f"There is no tool called {call.name!r}."}
        try:
            tainted = self._tainted or self._saw_screen()
            decision = self._gate.decide(tool, call.args, tainted=tainted)
        except ToolError as exc:
            return {"error": str(exc)}
        if decision is Decision.ASK:
            asked = [r for r in self._runs.values() if r.asked and not (r.abandoned or r.withdrawn)]
            run.project = self._gate.project
            what = (call.name, call.args, run.project)
            for same in (r for r in asked if (r.call.name, r.call.args, r.project) == what):
                if same.refusal is not None:
                    return {"error": same.refusal}
                return WAITING if same.waiting else RUNNING
            others = [r for r in asked if r.waiting]
            run.asked = run.waiting = True
            run.batch.leave(call.call_id)  # the user may take a minute: the others do not wait
            for other in others:
                if other.turn < run.turn:  # what they said since replaces it
                    other.drop()
        try:
            refusal = await self._gate.admit(
                call,
                tool,
                decision,
                after_reading=tainted,
                on_shown=lambda: self._tell_it_waits(run),
            )
        except Exception:
            log.exception("could not ask about %s", call.name)
            refusal = f"{call.name} was not done: Jarvis failed to ask the user."
        finally:
            run.waiting = False
        if refusal is not None:
            run.refusal = refusal
            return {"error": refusal}
        run.acting = tool.capability in (Capability.CONTROL, Capability.SYSTEM)
        return await self._run(run, tool)

    def _tell_it_waits(self, run: _Run) -> None:
        waits = Answer(run.call.call_id, run.call.name, ASKING, Reply.INTERIM)
        sending = self._send(run.generation, waits)
        run.told = asyncio.ensure_future(sending)

    async def _run(self, run: _Run, tool: Tool) -> Mapping[str, Any]:
        answer = await self._outcome(run, tool)
        # Said outside the label: it is Jarvis's own word, and true also if the rest has failed.
        return {"done": run.half, **answer} if run.half else answer

    async def _outcome(self, run: _Run, tool: Tool) -> Mapping[str, Any]:
        call, outcome = run.call, "stopped"
        timeout_s = tool.timeout_s if isinstance(tool, Slow) else self._timeout_s
        try:
            async with asyncio.timeout(timeout_s):
                result = await tool.run(call.args)
                if result.then is not None:
                    self._gate.finished(call, "half done")
                    run.half = redact(result.output).text
                    result = await result.then()
            outcome = "failed" if result.error else "done"
        except TimeoutError:
            if run.acting:  # Windows may still be at it
                outcome = "unknown"
                return {
                    "error": f"{call.name} has not finished after {timeout_s:g} s. It may "
                    "still happen: tell the user, and do not repeat it."
                }
            return {"error": f"{call.name} took longer than {timeout_s:g} s and was stopped."}
        except ToolError as exc:
            outcome = "failed"
            return {"error": str(exc)}
        except Exception:
            outcome = "failed"
            log.exception("tool %s crashed", call.name)
            return {"error": f"{call.name} failed unexpectedly."}
        finally:
            self._gate.finished(call, outcome)
        # Tools redact their own output; this is the last line before it leaves the machine.
        text = redact(result.output).text
        run.picture = result.picture  # anybody can write what is on a screen
        run.untrusted = result.untrusted or result.picture is not None
        self._tainted = self._tainted or run.untrusted
        answer = label(tool.name, text) if result.untrusted else {"output": text}
        if result.error:  # an error message can quote a file or a program just as output can
            answer["error"] = answer.pop("output")
        return answer
