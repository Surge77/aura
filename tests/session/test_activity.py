from __future__ import annotations

from aura.session.activity import TurnActivity
from aura.voice.base import AudioOut, Interrupted, TurnComplete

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


def test_a_result_that_comes_while_aura_speaks_is_answered_after_that() -> None:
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
