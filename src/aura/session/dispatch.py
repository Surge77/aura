"""Runs the model's tool calls through the policy gate and owns their lifecycle (ADR-0016).

Every call becomes a task tracked by call ID. The server never cancels a NON_BLOCKING call once
its turn has ended (spike C), so AURA does: a new user turn abandons pending runs, and an
abandoned run answers with a SILENT result, so the model learns the call ended without starting to
talk about work the user already moved on from. Calls the server itself withdraws get no answer.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from aura.policy import Decision, Policy
from aura.redact import redact
from aura.session.untrusted import label
from aura.tools.base import Capability, ToolError, ToolRegistry
from aura.voice.base import ToolCall

log = logging.getLogger(__name__)

TOOL_TIMEOUT_S = 30.0

# (connection generation, call id, tool name, result, silent) -> whether it was delivered
ResultSender = Callable[[int, str, str, Mapping[str, Any], bool], Awaitable[bool]]

CANCELLED = {"error": "Cancelled: the user started a new turn. Do not mention this call."}


@dataclass
class _Run:
    call: ToolCall
    generation: int
    task: asyncio.Task[None] | None = None
    started: bool = False  # cancelling a task before its first step skips its cleanup
    abandoned: bool = False  # by AURA: answer SILENT
    withdrawn: bool = False  # by the server: do not answer
    sending: bool = False  # the result is on its way; cancelling now could cut a frame

    def stop(self) -> None:
        """Cancel the work in progress. A run that has not started sees its flags instead."""
        if self.started and not self.sending and self.task is not None:
            self.task.cancel()


class ToolDispatcher:
    def __init__(
        self,
        registry: ToolRegistry,
        policy: Policy,
        send: ResultSender,
        *,
        timeout_s: float = TOOL_TIMEOUT_S,
        screen_armed: Callable[[], bool] = lambda: False,
    ) -> None:
        self._registry = registry
        self._policy = policy
        self._send = send
        self._timeout_s = timeout_s
        self._screen_armed = screen_armed
        self._runs: dict[str, _Run] = {}
        self._closing = False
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
        run = _Run(call, generation, abandoned=abandoned)
        self._runs[call.call_id] = run
        run.task = asyncio.create_task(self._lifecycle(run), name=f"tool:{call.name}")

    def abandon_all(self) -> int:
        """The user moved on: stop every pending run. Returns how many were pending."""
        self._tainted = False
        runs = list(self._runs.values())
        for run in runs:
            run.abandoned = True
            run.stop()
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
                result = CANCELLED if run.abandoned else await self._execute(call)
            except asyncio.CancelledError:
                if self._closing or run.withdrawn or not run.abandoned:
                    raise
                task = asyncio.current_task()
                if task is not None:
                    task.uncancel()  # our own cancel, handled: later awaits must not see it
                result = CANCELLED
            if run.withdrawn:
                return
            silent = run.abandoned
            run.sending = True
            delivered = await self._send(run.generation, call.call_id, call.name, result, silent)
            if delivered:
                self.sent.append((call.call_id, silent))
            else:
                log.info("result for %s dropped: its connection is gone", call.call_id)
        finally:
            self._runs.pop(call.call_id, None)

    async def _execute(self, call: ToolCall) -> Mapping[str, Any]:
        tool = self._registry.get(call.name)
        if tool is None:
            return {"error": f"There is no tool called {call.name!r}."}
        decision = self._policy.decide(
            tool.capability, screen_armed=self._screen_armed(), tainted=self._tainted
        )
        if decision is not Decision.ALLOW:
            return {"error": _refusal(tool.capability, decision)}
        try:
            async with asyncio.timeout(self._timeout_s):
                result = await tool.run(call.args)
        except TimeoutError:
            return {"error": f"{call.name} took longer than {self._timeout_s:g} s and was stopped."}
        except ToolError as exc:
            return {"error": str(exc)}
        except Exception:
            log.exception("tool %s crashed", call.name)
            return {"error": f"{call.name} failed unexpectedly."}
        # Tools redact their own output; this is the last line before it leaves the machine.
        text = redact(result.output).text
        self._tainted = self._tainted or result.untrusted
        answer = label(tool.name, text) if result.untrusted else {"output": text}
        if result.error:  # an error message can quote a file or a program just as output can
            answer["error"] = answer.pop("output")
        return answer


def _refusal(capability: Capability, decision: Decision) -> str:
    if decision is Decision.ASK:
        # Physical confirmation arrives in M2 (PLAN 2.3); until then "ask" can only mean "no".
        return (
            f"Refused: {capability} actions need the user's physical confirmation, which this "
            "version of AURA cannot ask for yet. Tell the user; do not retry."
        )
    if capability is Capability.SCREEN:
        return "Refused: the user has not armed the screen for this turn. Do not retry."
    if capability is Capability.NOTES:
        return (
            "Refused: notes cannot be changed right after reading files. Tell the user what you "
            "would change and ask if you should; when they say yes, call this again."
        )
    return f"Refused: AURA's policy does not allow {capability} actions. Do not retry."
