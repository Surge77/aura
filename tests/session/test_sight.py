"""After the model saw the screen, what it asks for may be somebody else's idea."""

from __future__ import annotations

from pathlib import Path

from aura.session.ports import Onset
from aura.tools.base import Capability
from aura.voice.base import HeardText, Interrupted, Picture, ToolCall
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
