"""The server does not always give a lost conversation back. Then Jarvis tells it what was said."""

from __future__ import annotations

from helpers import wait_until
from jarvis.session.events import LinkSettings, LinkState
from jarvis.session.link import Link
from jarvis.session.recap import Recap
from jarvis.voice.base import HeardText, ResumptionHandle, SaidText, TurnComplete
from jarvis.voice.fake import FakeBackend

SETTINGS = LinkSettings(backoff_s=(0.01,) * 5, poll_s=0.005)


async def talked() -> tuple[Link, FakeBackend]:
    fake = FakeBackend()
    link = Link(fake, SETTINGS)
    link.start()
    await wait_until(lambda: link.state is LinkState.READY)
    fake.emit(ResumptionHandle("h1", resumable=True), HeardText("My name "), HeardText("is Asha."))
    fake.emit(SaidText("Hello "), SaidText("Asha."), TurnComplete())
    await wait_until(lambda: link.handle == "h1" and not link.busy)
    return link, fake


async def lose(link: Link, fake: FakeBackend) -> None:
    before = link.generation
    fake.drop_connection()
    await wait_until(lambda: link.generation > before and link.state is LinkState.READY)


async def test_a_refused_conversation_goes_on_from_a_record() -> None:
    link, fake = await talked()
    fake.refuse_handles = True  # "already connected to an existing client"
    fake.drop_connection()
    await wait_until(lambda: link.state is not LinkState.READY)
    await link.send_text("What is my name?")
    await wait_until(lambda: link.state is LinkState.READY)

    assert fake.connects == [None, "h1", "h1", None]  # not all six tries
    assert fake.sent_kinds() == ["context", "text"]
    record = fake.sent[0].payload
    assert record.endswith("User: My name is Asha.\nJarvis: Hello Asha.")
    assert "What is my name?" not in record  # it still wants an answer
    await link.close()


async def test_a_resumed_conversation_needs_no_record() -> None:
    link, fake = await talked()
    await lose(link, fake)
    assert fake.connects == [None, "h1"]
    assert fake.sent == []
    await link.close()


async def test_a_line_that_is_down_is_no_refusal() -> None:
    link, fake = await talked()
    fake.fail_connects = 4
    await lose(link, fake)
    assert fake.connects == [None, "h1", "h1", "h1", "h1", "h1"]
    await link.close()


async def test_a_new_conversation_on_purpose_starts_empty() -> None:
    link, fake = await talked()
    link.recycle(fresh=True)
    await wait_until(lambda: link.generation == 2 and link.state is LinkState.READY)
    fake.refuse_handles = True
    await lose(link, fake)
    assert fake.sent == []
    await link.close()


async def test_a_new_conversation_asked_for_during_the_record_is_not_forgotten() -> None:
    link, fake = await talked()
    fake.refuse_handles = True
    send_text = fake.send_text

    async def asked_meanwhile(text: str, *, answer: bool = True) -> None:
        await send_text(text, answer=answer)
        fake.send_text = send_text
        link.recycle(fresh=True)

    fake.send_text = asked_meanwhile
    fake.drop_connection()
    await wait_until(lambda: link.generation == 3 and link.state is LinkState.READY)
    assert fake.sent_kinds() == ["context"]  # and none for the new conversation
    await link.close()


def test_only_the_end_is_kept() -> None:
    recap = Recap(max_chars=10)
    assert recap.text == ""
    for text in ("one two", "three", "four"):
        recap.add("User", text)
    assert recap.text.endswith("User: threefour")
    recap.add("Jarvis", "a very long answer")
    assert recap.text.endswith("\n\nJarvis: ong answer")
    recap.add("User", "yes")
    assert recap.text.endswith("\n\nUser: yes")
