"""Input buffered during a reconnect must come out in order, bounded, never losing a turn end."""

from jarvis.session.buffer import BYTES_PER_SECOND, InputBuffer, Pending


def drain(buffer: InputBuffer) -> list[Pending]:
    return [buffer.pop() for _ in range(len(buffer))]


def test_keeps_order() -> None:
    buffer = InputBuffer()
    items = [Pending("audio", audio=b"\x01\x00"), Pending("end_turn"), Pending("text", text="hi")]
    for item in items:
        buffer.add(item)

    assert drain(buffer) == items


def test_audio_over_the_cap_drops_the_oldest_audio_only() -> None:
    buffer = InputBuffer(max_audio_s=1.0)
    second = b"\x00" * BYTES_PER_SECOND
    buffer.add(Pending("audio", audio=second))
    buffer.add(Pending("end_turn"))
    buffer.add(Pending("audio", audio=b"\x02" * BYTES_PER_SECOND))

    kept = drain(buffer)

    assert [item.kind for item in kept] == ["end_turn", "audio"]
    assert kept[1].audio[:1] == b"\x02"
    assert buffer.dropped_audio_bytes == BYTES_PER_SECOND


def test_push_back_returns_an_item_to_the_front() -> None:
    buffer = InputBuffer()
    buffer.add(Pending("text", text="a"))
    buffer.add(Pending("text", text="b"))
    first = buffer.pop()
    buffer.push_back(first)

    assert [item.text for item in drain(buffer)] == ["a", "b"]


def test_push_back_counts_toward_the_cap() -> None:
    buffer = InputBuffer(max_audio_s=1.0)
    chunk = Pending("audio", audio=b"\x00" * BYTES_PER_SECOND)
    buffer.add(chunk)
    buffer.push_back(buffer.pop())
    buffer.add(Pending("audio", audio=b"\x01" * 2))

    assert buffer.dropped_audio_bytes == BYTES_PER_SECOND


def test_push_back_trims_audio_that_arrived_during_the_failed_send() -> None:
    buffer = InputBuffer(max_audio_s=1.0)
    buffer.add(Pending("audio", audio=b"\x01" * BYTES_PER_SECOND))
    sending = buffer.pop()
    buffer.add(Pending("audio", audio=b"\x02" * BYTES_PER_SECOND))
    buffer.add(Pending("end_turn"))

    buffer.push_back(sending)

    kept = drain(buffer)
    assert [item.kind for item in kept] == ["audio", "end_turn"]
    assert kept[0].audio[:1] == b"\x02"
    assert buffer.dropped_audio_bytes == BYTES_PER_SECOND


def test_whole_turns_outlive_the_cap() -> None:
    buffer = InputBuffer(max_audio_s=1.0)
    turn = Pending("turn", audio=b"\x01" * BYTES_PER_SECOND * 2, text="note")
    buffer.add(turn)
    buffer.add(Pending("audio", audio=b"\x02" * BYTES_PER_SECOND))

    assert drain(buffer) == [turn]
