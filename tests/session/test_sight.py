"""After the model saw the screen, what it asks for may be somebody else's idea."""

from __future__ import annotations

from pathlib import Path

from aura.session.buffer import InputBuffer, Pending
from aura.session.events import LinkState
from aura.session.ports import Onset
from aura.tools.base import Capability
from aura.voice.base import AudioOut, HeardText, Interrupted, Picture, ToolCall, TurnComplete
from helpers import wait_until
from session_rig import Rig, make_rig

PICTURE = Picture(b"jpeg", "[the screen]")


async def refused(rig: Rig, call_id: str) -> bool:
    """A CONTROL call: free, unless the model read something untrusted."""
    before = len(rig.results())
    rig.fake.emit(ToolCall(call_id, "probe"))
    await wait_until(lambda: len(rig.results()) > before)
    result = str(rig.results()[-1]["result"])
    assert "Cancelled" not in result
    return "approval key" in result


async def speak(rig: Rig) -> None:
    assert rig.session.voice_onset() is Onset.TURN
    await rig.session.send_audio(b"\1\0" * 160)


async def test_the_picture_counts_as_read_until_the_next_question(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    rig.tool.capability, rig.tool.untrusted = Capability.CONTROL, False
    session = rig.session
    assert session.begin_turn()
    session.sight.show(PICTURE)
    await speak(rig)
    assert rig.fake.sent_kinds() == ["picture", "audio"]
    assert await refused(rig, "a")

    rig.fake.emit(Interrupted())  # late news about an older answer changes nothing
    assert await refused(rig, "b")

    assert session.begin_turn()  # it was only a cough: nobody has asked anything yet
    rig.fake.emit(Interrupted())
    await speak(rig)
    assert await refused(rig, "c")

    rig.fake.emit(HeardText("what is this?"))
    await wait_until(lambda: session.understood == 1)
    assert await refused(rig, "d")
    for _ in range(2):  # what it says about each of the two results
        rig.fake.emit(TurnComplete(), AudioOut(b"\1\0"))

    await wait_until(lambda: not session.link.activity.awaited)
    assert session.begin_turn()  # a new question
    rig.fake.emit(Interrupted())
    await speak(rig)
    assert not await refused(rig, "e")
    await session.close()


async def test_a_picture_goes_in_front_of_words_said_over_aura(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    rig.session.confirm_barge_in()
    rig.session.sight.show(PICTURE)
    rig.session.finish_barge_in(b"\1\0" * 160)
    await wait_until(lambda: "turn" in rig.fake.sent_kinds())
    assert rig.fake.sent_kinds() == ["picture", "turn"]
    await rig.session.close()


async def test_a_typed_question_is_a_new_one(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    rig.tool.capability, rig.tool.untrusted = Capability.CONTROL, False
    assert await rig.session.ask("what is this?", PICTURE)
    assert await refused(rig, "a")
    rig.fake.emit(TurnComplete(), AudioOut(b"\1\0"))
    await wait_until(lambda: not rig.session.link.activity.awaited)
    assert await rig.session.ask("open the calculator")
    rig.fake.emit(Interrupted())
    assert not await refused(rig, "b")
    assert await rig.session.ask("and this?", PICTURE)
    rig.fake.emit(Interrupted())
    assert await refused(rig, "c")
    await rig.session.close()


async def test_a_picture_waits_for_the_connection(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    rig.fake.drop_connection()
    assert await rig.session.ask("what is this?", PICTURE)
    await wait_until(lambda: "text" in rig.fake.sent_kinds())
    assert rig.fake.sent_kinds() == ["picture", "text"]
    await rig.session.close()


async def test_the_key_withdraws_a_picture_that_waits_for_the_connection(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    session = rig.session
    assert session.begin_turn()
    session.sight.show(PICTURE)
    session.link.state = LinkState.CONNECTING
    await speak(rig)  # both wait now
    assert len(session.link.buffer) == 2
    session.hush()
    assert session.link.buffer.pop().kind == "audio"
    assert len(session.link.buffer) == 0
    await session.close()


def test_a_withdrawn_picture_does_not_come_back_when_sending_it_failed() -> None:
    buffer = InputBuffer()
    item = Pending("picture", picture=PICTURE, batch=buffer.batch)
    buffer.add(item)
    popped = buffer.pop()
    buffer.push_back(popped)
    assert len(buffer) == 1
    popped = buffer.pop()
    buffer.forget_pictures()
    buffer.push_back(popped)
    buffer.add(item)
    assert len(buffer) == 0


async def test_an_answer_still_to_come_keeps_the_restriction(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    rig.tool.capability, rig.tool.untrusted = Capability.CONTROL, False
    session = rig.session
    assert session.begin_turn()
    session.sight.show(PICTURE)
    await speak(rig)
    await session.end_turn()
    rig.fake.emit(HeardText("what is this?"))
    await wait_until(lambda: session.understood == 1)

    session.link.activity.write_off()  # it takes longer than anybody waits
    assert session.begin_turn()  # the key, before the answer has started: it cannot be muted
    assert await refused(rig, "a")
    await session.close()


async def test_a_picture_stays_with_the_words_it_was_taken_for(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    session = rig.session
    assert await session.ask("a question")  # until its answer starts, interruptions wait
    session.confirm_barge_in()
    session.finish_barge_in(b"\1\0" * 160)
    session.confirm_barge_in()
    session.sight.show(PICTURE)  # while the second one is spoken
    rig.fake.emit(AudioOut(b"\1\0" * 160))
    await wait_until(lambda: rig.fake.sent_kinds().count("turn") == 1)
    assert "picture" not in rig.fake.sent_kinds()
    session.finish_barge_in(b"\1\0" * 160)
    rig.fake.emit(AudioOut(b"\1\0" * 160))
    await wait_until(lambda: rig.fake.sent_kinds().count("turn") == 2)
    assert rig.fake.sent_kinds() == ["text", "turn", "picture", "turn"]
    await session.close()


def test_a_picture_is_not_sent_without_the_words_about_it() -> None:
    buffer = InputBuffer(max_audio_s=1)
    second = b"\1\0" * 16_000
    buffer.add(Pending("picture", picture=PICTURE))
    buffer.add(Pending("audio", audio=second[:16_000]))
    buffer.add(Pending("audio", audio=second[:16_000]))
    buffer.add(Pending("end_turn"))
    buffer.add(Pending("audio", audio=second[:16_000]))  # half of the words are left
    assert len(buffer) == 4
    buffer.add(Pending("audio", audio=second[:16_000]))  # and now none
    assert [buffer.pop().kind for _ in range(len(buffer))] == ["end_turn", "audio", "audio"]
