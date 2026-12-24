from __future__ import annotations

from jarvis.session.activity import TurnActivity
from jarvis.voice.base import AudioOut, Interrupted, ToolCall, TurnComplete

SOUND = AudioOut(b"\1\0")


def activity() -> TurnActivity:
    return TurnActivity(lambda: 0.0, answer_wait_s=10)


def test_an_answer_is_owed_until_it_is_complete() -> None:
    turn = activity()
    turn.expect_answer()
    assert turn.busy
    turn.observe(SOUND)
    turn.observe(TurnComplete())
    assert not turn.busy


def test_a_result_that_comes_while_jarvis_speaks_is_answered_after_that() -> None:
    """The user was quick with the key: "please press the ..." is not the answer to the result."""
    turn = activity()
    turn.expect_answer()
    turn.observe(SOUND)
    turn.expect_answer()  # the result
    turn.observe(TurnComplete())
    assert turn.busy  # reconnecting now would lose the answer
    turn.observe(SOUND)
    turn.observe(TurnComplete())
    assert not turn.busy


def test_a_question_that_interrupts_is_still_owed_an_answer() -> None:
    turn = activity()
    turn.expect_answer()
    turn.observe(SOUND)
    turn.expect_answer()  # spoken over the answer
    turn.observe(Interrupted())
    turn.observe(TurnComplete())
    assert turn.busy
    turn.observe(SOUND)
    turn.observe(TurnComplete())
    assert not turn.busy


def test_two_things_that_come_while_jarvis_speaks_are_answered_one_by_one() -> None:
    """It explains, asks for the key and gets the result, all before it has finished explaining."""
    turn = activity()
    turn.expect_answer()
    turn.observe(SOUND)
    turn.observe(ToolCall("1", "edit_file", {}))
    turn.expect_answer()  # "waits for the key"
    turn.expect_answer()  # "changed"
    turn.observe(TurnComplete())
    turn.observe(SOUND)  # "please press the key"
    turn.observe(TurnComplete())
    assert turn.busy
    assert turn.awaited
    turn.observe(SOUND)  # what became of it
    assert not turn.awaited
    turn.observe(TurnComplete())
    assert not turn.busy


def test_two_results_answered_together_do_not_keep_it_busy_for_long() -> None:
    now = [0.0]
    turn = TurnActivity(lambda: now[0], answer_wait_s=10)
    turn.expect_answer()
    turn.observe(ToolCall("1", "read_file", {}))
    turn.observe(ToolCall("2", "read_file", {}))
    turn.expect_answer()
    turn.expect_answer()
    turn.observe(TurnComplete())
    turn.observe(SOUND)
    turn.observe(TurnComplete())
    now[0] = 3.0
    assert not turn.busy
    turn.expect_answer()  # the next question counts from the start
    turn.observe(SOUND)
    turn.observe(TurnComplete())
    assert not turn.busy


def test_a_late_answer_is_awaited_however_long_it_takes() -> None:
    now = [0.0]
    turn = TurnActivity(lambda: now[0], answer_wait_s=10)
    turn.expect_answer()
    now[0] = 60.0
    turn.expect_answer()
    turn.observe(SOUND)
    assert turn.awaited  # one of the two
    turn.observe(TurnComplete())
    now[0] = 63.0
    assert not turn.awaited  # they were answered together
    turn.expect_answer()
    turn.observe(SOUND)
    assert not turn.awaited


def test_an_interruption_does_not_hide_an_answer_that_may_still_come() -> None:
    turn = activity()
    turn.expect_answer()
    turn.observe(SOUND)
    turn.expect_answer()
    turn.expect_answer()
    turn.observe(Interrupted())
    turn.observe(SOUND)
    assert turn.awaited
