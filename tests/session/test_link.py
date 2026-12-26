"""The link hides reconnects; these tests drive every reason for one through the fake backend."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import pytest

from helpers import wait_until
from jarvis.session.answer import Answer
from jarvis.session.events import Connected, Disconnected, LinkEvent, LinkSettings, LinkState
from jarvis.session.link import Link
from jarvis.voice.base import AudioOut, GoAway, Reply, ResumptionHandle, SaidText, TurnComplete
from jarvis.voice.fake import FakeBackend

FAST = LinkSettings(idle_recycle_s=30.0, backoff_s=(0.01, 0.01), poll_s=0.005)


class Run:
    """A started link, with every event it forwards collected in the background."""

    def __init__(self, link: Link, fake: FakeBackend) -> None:
        self.link = link
        self.fake = fake
        self.seen: list[LinkEvent] = []
        self._task = asyncio.create_task(self._collect())

    async def _collect(self) -> None:
        async for event in self.link.events():
            self.seen.append(event)

    def of(self, kind: type) -> list[LinkEvent]:
        return [e for e in self.seen if isinstance(e, kind)]

    async def close(self) -> None:
        await self.link.close()
        await self._task


@pytest.fixture
async def run() -> AsyncIterator[Run]:
    fake = FakeBackend()
    link = Link(fake, FAST)
    link.start()
    started = Run(link, fake)
    await wait_until(lambda: link.state is LinkState.READY)
    yield started
    await started.close()


async def make_run(settings: LinkSettings, fake: FakeBackend | None = None, **kw: object) -> Run:
    fake = fake or FakeBackend()
    link = Link(fake, settings, **kw)  # type: ignore[arg-type]
    link.start()
    return Run(link, fake)


async def test_connects_ahead_of_the_user(run: Run) -> None:
    assert run.fake.connects == [None]
    await wait_until(lambda: run.of(Connected) != [])
    assert run.of(Connected) == [Connected(1, resumed=False, reason="start")]


async def test_forwards_events_but_keeps_handles_to_itself(run: Run) -> None:
    run.fake.emit(
        ResumptionHandle("h1", resumable=True),
        AudioOut(b"\x01\x00"),
        ResumptionHandle("", resumable=False),  # mid-generation: not resumable, keep h1
        TurnComplete(),
    )
    await wait_until(lambda: run.of(TurnComplete) != [])

    assert run.link.handle == "h1"
    assert run.of(ResumptionHandle) == []
    assert run.of(AudioOut) == [AudioOut(b"\x01\x00")]


async def test_an_unexpected_drop_reconnects_with_the_handle(run: Run) -> None:
    run.fake.emit(ResumptionHandle("h1", resumable=True))
    await wait_until(lambda: run.link.handle == "h1")

    run.fake.drop_connection()
    await wait_until(lambda: len(run.of(Connected)) == 2)

    assert run.fake.connects == [None, "h1"]
    assert run.of(Disconnected) == [Disconnected("dropped", mid_turn=False)]
    assert run.of(Connected)[1] == Connected(2, resumed=True, reason="dropped")
    assert run.link.generation == 2


async def test_input_during_a_reconnect_is_replayed_in_order(run: Run) -> None:
    run.fake.drop_connection()
    await run.link.send_audio(b"\x01\x00")  # the socket is gone: the send fails and is kept
    await run.link.end_turn()
    await wait_until(lambda: run.link.state is LinkState.READY and len(run.fake.connects) == 2)

    assert run.fake.sent_kinds() == ["audio", "end_turn"]
    assert run.link.cold


async def test_go_away_while_idle_reconnects_at_once(run: Run) -> None:
    run.fake.emit(ResumptionHandle("h1", resumable=True), GoAway(seconds_left=30))
    await wait_until(lambda: len(run.fake.connects) == 2)

    assert run.fake.connects == [None, "h1"]
    await wait_until(lambda: run.of(Disconnected) != [])
    assert run.of(Disconnected) == [Disconnected("go_away", mid_turn=False)]


async def test_go_away_mid_answer_waits_for_the_turn_to_end(run: Run) -> None:
    run.fake.emit(AudioOut(b"\x01\x00"), GoAway(seconds_left=30))
    await wait_until(lambda: run.of(AudioOut) != [])
    await asyncio.sleep(0.05)
    assert run.fake.connects == [None]  # still answering: no reconnect yet

    run.fake.emit(TurnComplete())
    await wait_until(lambda: len(run.fake.connects) == 2)


async def test_go_away_deadline_wins_over_a_long_answer(run: Run) -> None:
    run.fake.emit(AudioOut(b"\x01\x00"), GoAway(seconds_left=1.05))  # margin is 1 s
    await wait_until(lambda: len(run.fake.connects) == 2)

    await wait_until(lambda: run.of(Disconnected) != [])
    assert run.of(Disconnected) == [Disconnected("go_away", mid_turn=True)]


async def test_an_idle_connection_is_recycled_before_the_server_drops_it() -> None:
    settings = LinkSettings(idle_recycle_s=0.05, backoff_s=(), poll_s=0.005)
    run = await make_run(settings)
    await wait_until(lambda: run.of(Disconnected) != [])

    assert run.of(Disconnected)[0] == Disconnected("idle", mid_turn=False)
    await wait_until(lambda: len(run.fake.connects) >= 2)
    await run.close()


async def test_no_idle_recycle_while_tools_are_running() -> None:
    settings = LinkSettings(idle_recycle_s=0.02, backoff_s=(), poll_s=0.005)
    running = [True]
    run = await make_run(settings, busy=lambda: running[0])
    await asyncio.sleep(0.1)
    assert run.fake.connects == [None]

    running[0] = False
    await wait_until(lambda: len(run.fake.connects) == 2)
    await run.close()


async def test_failed_connects_back_off_then_succeed() -> None:
    fake = FakeBackend()
    fake.fail_connects = 2
    run = await make_run(FAST, fake)
    await wait_until(lambda: run.link.state is LinkState.READY)

    assert [a.ok for a in run.link.attempts] == [False, False, True]
    await run.close()


async def test_after_the_last_try_it_goes_offline_until_asked() -> None:
    fake = FakeBackend()
    fake.fail_connects = 3  # every try of the first round
    run = await make_run(FAST, fake)
    await wait_until(lambda: run.link.state is LinkState.OFFLINE)
    assert run.of(Disconnected) == [Disconnected("offline", mid_turn=False)]

    await run.link.send_text("are you there?")  # kept while offline
    run.link.ensure_ready()
    await wait_until(lambda: run.link.state is LinkState.READY)

    assert run.of(Connected)[-1].reason == "revive"  # type: ignore[union-attr]
    assert run.fake.sent_kinds() == ["text"]
    await run.close()


async def test_the_last_try_of_a_round_drops_a_rejected_handle(run: Run) -> None:
    run.fake.emit(ResumptionHandle("stale", resumable=True))
    await wait_until(lambda: run.link.handle == "stale")
    run.fake.fail_connects = 2  # both tries with the handle fail; the fresh one succeeds
    run.fake.drop_connection()
    await wait_until(lambda: len(run.of(Connected)) == 2)

    assert run.fake.connects == [None, "stale", "stale", None]
    assert run.link.handle is None


async def test_tool_results_only_go_to_the_connection_that_asked(run: Run) -> None:
    assert await run.link.send_tool_result(1, Answer("c1", "probe", {"output": "x"}))

    run.fake.drop_connection()
    await wait_until(lambda: run.link.generation == 2 and run.link.state is LinkState.READY)

    assert not await run.link.send_tool_result(1, Answer("c2", "probe", {}, Reply.SILENT))
    assert run.fake.sent_kinds() == ["tool_result"]


async def test_recycle_resumes_after_the_turn(run: Run) -> None:
    run.fake.emit(ResumptionHandle("h1", resumable=True), AudioOut(b"\x01\x00"))
    await wait_until(lambda: run.of(AudioOut) != [])
    run.link.recycle()
    await asyncio.sleep(0.05)
    assert run.fake.connects == [None]

    run.fake.emit(TurnComplete())
    await wait_until(lambda: run.fake.connects == [None, "h1"])


async def test_buffered_audio_is_capped() -> None:
    settings = LinkSettings(max_buffered_audio_s=0.001, backoff_s=(), poll_s=0.005)
    fake = FakeBackend()
    fake.fail_connects = 1
    run = await make_run(settings, fake)
    await wait_until(lambda: run.link.state is LinkState.OFFLINE)

    await run.link.send_audio(b"\x00" * 64)
    await run.link.send_audio(b"\x01" * 16)

    assert run.link.buffer.dropped_audio_bytes == 64
    await run.close()


async def test_close_ends_the_event_stream(run: Run) -> None:
    await run.close()

    assert run.link.state is LinkState.STOPPED
    with pytest.raises(Exception, match="not connected"):
        await run.fake.send_text("late")


async def test_a_model_turn_ends_a_user_turn_that_never_sent_end_turn(run: Run) -> None:
    await run.link.send_audio(b"\x00\x00")
    assert run.link.busy

    run.fake.emit(TurnComplete())
    await wait_until(lambda: run.of(TurnComplete) != [])

    assert not run.link.busy


async def test_go_away_waits_for_an_answer_that_has_not_started(run: Run) -> None:
    await run.link.send_text("what changed?")
    run.fake.emit(GoAway(seconds_left=30))
    await asyncio.sleep(0.05)
    assert run.fake.connects == [None]  # nothing generated yet, but an answer is owed

    run.fake.emit(AudioOut(b"\x01\x00"), TurnComplete())
    await wait_until(lambda: len(run.fake.connects) == 2)


async def test_a_turn_the_server_never_answers_does_not_block_reconnects() -> None:
    settings = LinkSettings(backoff_s=(), poll_s=0.005, answer_wait_s=0.05)
    run = await make_run(settings)
    await wait_until(lambda: run.link.state is LinkState.READY)
    await run.link.send_audio(b"\x00\x00")
    await run.link.end_turn()  # a cough: the server has nothing to answer

    run.link.recycle()
    await wait_until(lambda: len(run.fake.connects) == 2)
    await run.close()


async def test_a_late_caption_does_not_make_the_link_busy(run: Run) -> None:
    run.fake.emit(AudioOut(b"\x01\x00"), TurnComplete(), SaidText("the end."))
    await wait_until(lambda: run.of(SaidText) != [])

    assert not run.link.busy


async def test_a_fresh_recycle_forgets_the_conversation(run: Run) -> None:
    run.fake.emit(ResumptionHandle("h1", resumable=True))
    await wait_until(lambda: run.link.handle == "h1")

    run.link.recycle("outgrown", fresh=True)
    await wait_until(lambda: len(run.of(Connected)) == 2)

    assert run.fake.connects == [None, None]
    assert run.link.handle is None


async def test_a_fresh_start_requested_while_connecting_is_not_lost() -> None:
    class SlowBackend(FakeBackend):
        async def connect(self, resume_handle: str | None = None) -> None:
            await super().connect(resume_handle)
            if len(self.connects) == 2:
                link.recycle("outgrown", fresh=True)  # this connection is already resuming

    fake = SlowBackend()
    link = Link(fake, FAST)
    link.start()
    run = Run(link, fake)
    await wait_until(lambda: link.state is LinkState.READY)
    fake.emit(ResumptionHandle("h1", resumable=True))
    await wait_until(lambda: link.handle == "h1")

    fake.drop_connection()
    await wait_until(lambda: len(run.of(Connected)) == 3)

    assert fake.connects == [None, "h1", None]
    await run.close()
