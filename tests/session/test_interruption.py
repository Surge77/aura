"""What the user says over Jarvis reaches the server whole, when it can be heard (ADR-0023)."""

from __future__ import annotations

from helpers import wait_until
from jarvis.session.events import LinkState
from jarvis.session.interruption import heard_part, note_for
from jarvis.session.ports import State
from jarvis.voice.base import (
    AudioOut,
    HeardText,
    Interrupted,
    SaidText,
    ToolCall,
    TurnComplete,
    Usage,
)
from session_rig import Rig

SAID = b"\x05\x00"


def turns(rig: Rig) -> list[tuple[bytes, str]]:
    return [s.payload for s in rig.fake.sent if s.kind == "turn"]


async def speaking(rig: Rig, words: str = "") -> None:
    await rig.session.ask("talk")
    rig.fake.emit(*([SaidText(words)] if words else []), AudioOut(b"\x01\x00"))
    await wait_until(lambda: rig.speaker.playing)


def interrupt(rig: Rig, pcm: bytes = SAID) -> None:
    rig.session.voice_onset()
    rig.session.confirm_barge_in()
    rig.session.finish_barge_in(pcm)


async def test_the_server_learns_how_much_of_its_answer_was_heard(rig: Rig) -> None:
    await speaking(rig, "A race condition happens when")
    interrupt(rig)
    await wait_until(lambda: turns(rig) != [])

    [(pcm, note)] = turns(rig)
    assert pcm == SAID
    assert 'go on with the old answer from: "A race condition happens when"' in note
    assert rig.fake.sent_kinds() == ["text", "turn"]  # none of it was streamed


async def test_words_still_in_the_queue_were_not_heard(rig: Rig) -> None:
    """The server runs a second or so ahead of the speaker (measured 2026-12-22)."""
    await rig.session.ask("talk")
    rig.fake.emit(
        SaidText("One two three four five six seven eight nine ten"), AudioOut(bytes(100))
    )
    await wait_until(lambda: rig.speaker.playing)
    rig.speaker.unplayed = 60
    interrupt(rig)
    await wait_until(lambda: turns(rig) != [])

    assert 'from: "One two three four"' in turns(rig)[0][1]


def test_the_heard_part_ends_at_a_whole_word() -> None:
    assert heard_part("alpha beta gamma", 100, 0) == "alpha beta gamma"
    assert heard_part("alpha beta gamma", 100, 40) == "alpha"
    assert heard_part("alpha beta gamma", 100, 100) == ""
    assert heard_part("alpha beta gamma", 0, 0) == "alpha beta gamma"


async def test_a_tool_the_old_answer_still_asks_for_is_not_run(rig: Rig) -> None:
    await speaking(rig, "Let me see.")
    rig.session.voice_onset()
    rig.session.confirm_barge_in()  # the server does not know yet, and goes on
    rig.fake.emit(ToolCall("old", "probe", {}))
    await wait_until(lambda: rig.results() != [])

    assert rig.tool.runs == []
    assert rig.results()[0]["silent"] is True

    rig.session.finish_barge_in(SAID)
    await wait_until(lambda: turns(rig) != [])
    rig.fake.emit(Interrupted(), ToolCall("new", "probe", {}), TurnComplete())
    await wait_until(lambda: len(rig.results()) == 2)
    assert len(rig.tool.runs) == 1


async def test_an_interruption_waits_for_an_answer_that_is_about_to_start(rig: Rig) -> None:
    await rig.session.ask("talk")
    interrupt(rig)  # the server would drop it now
    interrupt(rig, b"\x06\x00")
    await rig.session.link.send_text("")  # any await: the sender had its chance
    assert turns(rig) == []
    assert rig.session.busy

    rig.fake.emit(AudioOut(b"\x01\x00"), SaidText("The old answer"))
    await wait_until(lambda: turns(rig) != [])
    pcm, note = turns(rig)[0]
    assert pcm == SAID
    assert "before the user heard any" in note
    assert rig.speaker.played == []


async def test_an_answer_that_never_starts_does_not_hold_it_back_for_ever(rig: Rig) -> None:
    now = [0.0]
    rig.session.link.activity = type(rig.session.link.activity)(lambda: now[0], 10.0)
    await rig.session.ask("a cough the detector took for speech")
    interrupt(rig)
    assert rig.session.link.activity.preparing

    now[0] = 1.6
    await wait_until(lambda: turns(rig) != [])


async def test_a_second_interruption_quotes_only_what_was_said_since(rig: Rig) -> None:
    await speaking(rig, "first part")
    interrupt(rig)
    await wait_until(lambda: len(turns(rig)) == 1)
    rig.fake.emit(Interrupted(), SaidText("second part"), AudioOut(b"\x02\x00"))
    await wait_until(lambda: rig.speaker.playing)
    interrupt(rig)
    await wait_until(lambda: len(turns(rig)) == 2)

    assert '"second part"' in turns(rig)[1][1]


async def test_a_new_turn_starts_with_nothing_heard(rig: Rig) -> None:
    await speaking(rig, "an old answer")
    rig.fake.emit(TurnComplete())
    await rig.hear_out()
    await speaking(rig)
    interrupt(rig)
    await wait_until(lambda: turns(rig) != [])

    assert "an old answer" not in turns(rig)[0][1]


async def test_the_talk_key_drops_an_interruption_not_yet_sent(rig: Rig) -> None:
    await rig.session.ask("talk")
    interrupt(rig)
    rig.session.begin_turn()
    rig.fake.emit(AudioOut(b"\x01\x00"), TurnComplete())
    await wait_until(lambda: not rig.session.link.activity.owed)
    assert turns(rig) == []

    await speaking(rig)
    interrupt(rig, b"\x06\x00")  # and the next one still goes out
    await wait_until(lambda: [pcm for pcm, _ in turns(rig)] == [b"\x06\x00"])


async def test_an_interruption_during_a_reconnect_is_sent_after_it(rig: Rig) -> None:
    await speaking(rig)
    rig.fake.drop_connection()
    interrupt(rig)
    await wait_until(lambda: rig.session.link.generation == 2 and turns(rig) != [])

    assert rig.session.link.state is LinkState.READY


async def test_at_the_quota_limit_jarvis_stops_but_the_words_are_not_sent(rig: Rig) -> None:
    await speaking(rig)
    rig.session.budget.limited = True  # the service has refused before
    rig.fake.emit(Usage(prompt_tokens=40_000, response_tokens=1_000))
    await wait_until(lambda: rig.session.budget.meter.used() > 0)
    rig.session.budget.meter.record(20_000)
    interrupt(rig)

    assert not rig.speaker.playing
    assert rig.session.state is State.IDLE
    assert not rig.session.busy or rig.session.link.generating  # nothing waits to be sent
    assert "ready again in" in rig.observer.notices[-1]
    assert turns(rig) == []


async def test_understood_counts_the_turns_the_server_made_out(rig: Rig) -> None:
    rig.fake.emit(HeardText("what"), ToolCall("c1", "probe"))
    await wait_until(lambda: rig.tool.runs != [])

    assert rig.session.understood == 1


def test_a_voice_that_was_checked_is_not_taken_for_somebody_else() -> None:
    assert "people talking to each other" in note_for("The old")
    note = note_for("The old", knows_voice=True)
    assert "people" not in note
    assert 'go on with the old answer from: "The old"' in note
