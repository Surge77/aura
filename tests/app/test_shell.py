"""Qt on the main thread, Jarvis on another: starting, talking to each other, and ending."""

from __future__ import annotations

import asyncio
import signal
import subprocess
import sys
import threading
import time

import pytest

pytest.importorskip("PySide6")

from jarvis.app import shell, start
from jarvis.app.hud import Hud
from jarvis.app.view import Controls, View, Watching
from jarvis.session.ports import State
from jarvis.talk import SetupError, TalkOptions


def test_what_happens_on_one_thread_is_shown_on_the_other(
    qt: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[tuple[State, bool]] = []
    main = threading.current_thread()

    class Watched(Hud):
        def show_view(self, view: View) -> None:
            seen.append((view.state, threading.current_thread() is main))

    async def talking(eyes: Watching) -> None:
        assert threading.current_thread() is not main
        eyes.on_state(State.LISTENING)
        eyes.on_state(State.THINKING)

    monkeypatch.setattr(shell, "Hud", Watched)
    shell.run(talking, in_pictures=False)
    assert seen == [(State.LISTENING, True), (State.THINKING, True)]


def test_why_it_cannot_start_reaches_the_user(qt: object) -> None:
    async def talking(_: Watching) -> None:
        raise SetupError("no key")

    with pytest.raises(SetupError, match="no key"):
        shell.run(talking, in_pictures=False)


def test_ctrl_c_ends_it_after_it_has_tidied_up(qt: object) -> None:
    tidied: list[bool] = []
    before = signal.getsignal(signal.SIGINT)

    async def talking(eyes: Watching) -> None:
        try:
            asyncio.get_running_loop().call_later(0.1, signal.raise_signal, signal.SIGINT)
            await asyncio.sleep(30)
        finally:
            await asyncio.sleep(0.05)
            tidied.append(True)

    started = time.monotonic()
    shell.run(talking, in_pictures=False)
    assert tidied == [True]
    assert time.monotonic() - started < 10
    assert signal.getsignal(signal.SIGINT) is before


_STUCK = """
import asyncio, signal, time
from jarvis.app import shell

async def talking(_):
    loop = asyncio.get_running_loop()
    loop.call_later(0.1, signal.raise_signal, signal.SIGINT)
    try:
        await asyncio.sleep(30)
    finally:
        loop.call_later(0.5, signal.raise_signal, signal.SIGINT)
        await asyncio.to_thread(time.sleep, 30)

shell.run(talking, in_pictures=False)
"""


def test_a_second_ctrl_c_ends_it_even_if_something_hangs() -> None:
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-c", _STUCK], capture_output=True, text=True, timeout=20
    )
    assert (done.returncode, done.stdout.strip()) == (130, "Ended without tidying up.")


def test_quit_in_the_tray_ends_it(qt: object, monkeypatch: pytest.MonkeyPatch) -> None:
    class Watched(Hud):
        def ready(self, controls: Controls) -> None:
            super().ready(controls)
            assert self.tray is not None
            self.tray.menu.actions()[-1].trigger()

    async def talking(eyes: Watching) -> None:
        loop, task = asyncio.get_running_loop(), asyncio.current_task()
        assert task is not None

        def end() -> None:
            loop.call_soon_threadsafe(task.cancel)

        def decide(number: int, approve: bool) -> None: ...

        eyes.ready(Controls(lambda: None, decide, end, lambda: 0.0, "A", "Y", "N"))
        await asyncio.sleep(30)

    monkeypatch.setattr(shell, "Hud", Watched)
    started = time.monotonic()
    shell.run(talking, in_pictures=False)
    assert time.monotonic() - started < 10


def test_stopped_before_it_began_it_never_begins() -> None:
    began: list[bool] = []

    async def main() -> None:
        began.append(True)

    core = shell.Core(main, lambda: None)
    core.stop()
    core.thread.start()
    core.thread.join(5)
    assert began == []


@pytest.mark.parametrize("wanted", [True, False])
def test_without_the_library_or_the_wish_there_is_no_display(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], *, wanted: bool
) -> None:
    given: list[object] = []

    async def talk(options: TalkOptions, eyes: Watching | None = None) -> None:
        given.append(eyes)

    monkeypatch.setattr(start, "talk", talk)
    monkeypatch.delattr("jarvis.app.shell")
    monkeypatch.setitem(__import__("sys").modules, "jarvis.app.shell", None)
    options = object.__new__(TalkOptions)
    object.__setattr__(options, "display", wanted)
    start.start(options)
    assert given == [None]
    assert ("not installed" in capsys.readouterr().out) is wanted


def test_nothing_of_the_display_is_left(qt: object, monkeypatch: pytest.MonkeyPatch) -> None:
    """Else Python deletes its windows later, in the middle of something else."""
    shiboken = pytest.importorskip("shiboken6")
    made: list[Hud] = []

    class Watched(Hud):
        def ready(self, controls: Controls) -> None:
            super().ready(controls)
            made.append(self)

    async def talking(eyes: Watching) -> None:
        def decide(number: int, approve: bool) -> None: ...

        eyes.ready(Controls(lambda: None, decide, lambda: None, lambda: 0.0, "A", "Y", "N"))
        eyes.on_state(State.LISTENING)
        await asyncio.sleep(0.05)

    monkeypatch.setattr(shell, "Hud", Watched)
    shell.run(talking, in_pictures=False)
    (hud,) = made
    for part in (hud, hud.captions, hud.card, hud.tray):
        assert not shiboken.isValid(part)
