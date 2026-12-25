"""After the model saw the screen, what it asks for may be somebody else's idea."""

from __future__ import annotations

from pathlib import Path

import pytest

from helpers import wait_until
from jarvis.session.answer import Answer
from jarvis.session.buffer import InputBuffer, Pending
from jarvis.session.events import LinkState
from jarvis.session.ports import Onset
from jarvis.tools.base import Capability
from jarvis.voice.base import (
    AudioOut,
    HeardText,
    Interrupted,
    Picture,
    ToolCall,
    TurnComplete,
)
from session_rig import Rig, make_rig

PICTURE = Picture(b"jpeg", "[the screen]")


async def refused(rig: Rig, call_id: str) -> bool:
    """A CONTROL call: free, unless the model read something untrusted."""
    before = len(rig.results())
    rig.fake.emit(ToolCall(call_id, "probe"), TurnComplete())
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


async def test_a_picture_goes_in_front_of_words_said_over_jarvis(tmp_path: Path) -> None:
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
    session.hush()
    waiting = session.link.buffer.pop()
    assert waiting.kind == "audio"
    assert waiting.picture is None
    await session.close()


def test_a_withdrawn_picture_does_not_come_back_when_sending_it_failed() -> None:
    buffer = InputBuffer()
    item = Pending("text", text="this?", picture=PICTURE, batch=buffer.batch)
    buffer.push_back(item)
    assert buffer.pop() == item
    buffer.forget_pictures()
    buffer.push_back(item)
    buffer.add(item)
    assert [buffer.pop().picture for _ in range(2)] == [None, None]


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
    half = b"\1\0" * 8_000
    first = Pending("audio", audio=half, picture=PICTURE)
    buffer.add(Pending("audio", audio=half))
    buffer.add(Pending("end_turn"))
    buffer.push_back(first)  # could not be sent
    buffer.add(Pending("audio", audio=half))  # the start of the words has to go
    assert buffer.pop().picture == PICTURE  # it goes with the rest of them
    buffer.push_back(first)
    buffer.add(Pending("audio", audio=half))
    buffer.add(Pending("audio", audio=half))  # and now all of them
    left = [buffer.pop() for _ in range(len(buffer))]
    assert [item.kind for item in left] == ["end_turn", "audio", "audio"]
    assert not any(item.picture for item in left)


async def test_a_picture_is_sent_again_if_its_question_was_lost(tmp_path: Path) -> None:
    """A new connection may know nothing of it."""
    rig = await make_rig(tmp_path)
    send_text, broken = rig.fake.send_text, [True]

    async def once_broken(text: str, *, answer: bool = True) -> None:
        if broken.pop() if broken else False:
            raise ConnectionError
        await send_text(text, answer=answer)

    rig.fake.send_text = once_broken
    assert await rig.session.ask("what is this?", PICTURE)
    await wait_until(lambda: "text" in rig.fake.sent_kinds())
    assert rig.fake.sent_kinds() == ["picture", "picture", "text"]
    await rig.session.close()


async def test_a_picture_that_came_after_the_last_word_is_not_kept(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path)
    assert rig.session.begin_turn()
    await speak(rig)
    rig.session.sight.show(PICTURE)
    await rig.session.end_turn()
    assert rig.session.sight.take() is None
    await rig.session.close()


async def test_the_key_during_the_sending_of_a_result_keeps_the_restriction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = await make_rig(tmp_path)
    link, seen = rig.session.link, list[bool]()

    async def slow(*_: object) -> None:
        seen.append(link.activity.awaited)

    monkeypatch.setattr(rig.fake, "send_tool_result", slow)
    assert await link.send_tool_result(link.generation, Answer("a", "probe", {}))
    assert seen == [True]
    await rig.session.close()
