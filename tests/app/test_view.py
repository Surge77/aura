from __future__ import annotations

from jarvis.app.view import MAX_CAPTION, Everywhere, Said, View, Watching
from jarvis.confirm import Request, Verdict
from jarvis.session.ports import State


class Clock:
    now = 100.0

    def __call__(self) -> float:
        return self.now


def watching() -> tuple[Watching, list[View], Clock]:
    shown, clock = list[View](), Clock()
    return Watching(shown.append, clock=clock), shown, clock


def test_the_words_of_a_turn_stay_until_the_next_ones() -> None:
    eyes, shown, clock = watching()
    eyes.on_state(State.LISTENING)
    eyes.on_caption("user", "What is")
    eyes.on_caption("jarvis", " It is\n")
    eyes.on_caption("user", " this?")  # the server is often late with these
    eyes.on_caption("jarvis", "a shop.")
    assert (eyes.view.user, eyes.view.heard(clock.now)) == ("What is this?", "It is a shop.")

    eyes.on_state(State.IDLE)
    eyes.on_state(State.LISTENING)
    assert eyes.view.heard(clock.now) == "It is a shop."
    eyes.on_caption("user", "Thanks")
    assert (eyes.view.user, eyes.view.jarvis) == ("Thanks", ())
    assert shown[-1] is eyes.view


def test_words_appear_when_the_voice_gets_there() -> None:
    """The service sends an answer much faster than it can be spoken."""
    eyes, _, clock = watching()
    waiting = [0.0, 2.5, 5.0]
    eyes.unplayed_s = lambda: waiting.pop(0)
    for text in ("One.", " Two.", " Three."):
        eyes.on_caption("jarvis", text)
    assert eyes.view.heard(clock.now) == "One."
    assert eyes.view.heard(clock.now + 3) == "One. Two."
    assert eyes.view.heard(clock.now + 5) == "One. Two. Three."

    clock.now += 3
    eyes.on_state(State.LISTENING)  # interrupted: the third was never said
    assert eyes.view.heard(clock.now + 60) == "One. Two."


def test_only_the_end_of_a_long_answer_is_kept() -> None:
    eyes, _, clock = watching()
    cuts = 0
    for number in range(2000):
        before = eyes.view.jarvis
        eyes.on_caption("jarvis", f" word{number}")
        cuts += len(eyes.view.jarvis) <= len(before)
    heard = eyes.view.heard(clock.now)
    assert len(heard) <= MAX_CAPTION
    assert heard.endswith("word1998 word1999")
    assert cuts < 20  # each one moves the lines on the screen


def test_a_request_is_shown_whole_and_goes_with_its_verdict() -> None:
    eyes, shown, clock = watching()
    long = "\n".join(f"line {n}\u202e" for n in range(200))
    eyes.on_request(Request(long, after_reading=True), 60)
    asked = eyes.view.asked
    assert asked is not None
    assert len(asked.lines) == 200
    assert asked.lines[7] == "line 7\\u202e"
    assert asked.after_reading
    assert asked.until == clock.now + 60
    assert eyes.asks(asked.number)

    eyes.on_verdict(Verdict.DENIED)
    assert (eyes.view.asked, eyes.view.notice) == (None, "Refused.")
    assert not eyes.asks(asked.number)
    eyes.on_request(Request(long, after_reading=True), 60)  # the same again is another request
    assert eyes.view.asked is not None
    assert not eyes.asks(asked.number)
    assert [view.asked is not None for view in shown] == [True, False, True]


def test_what_is_the_same_is_not_shown_again() -> None:
    eyes, shown, _ = watching()
    eyes.on_state(State.IDLE)
    assert shown == []


def test_everything_is_shown_in_both_places() -> None:
    (one, _, _), (two, _, _) = watching(), watching()
    both = Everywhere(one, two)
    both.on_state(State.SPEAKING)
    both.on_caption("jarvis", "Hello")
    both.on_notice("Quota low")
    both.on_request(Request("Open x"), 60)
    assert one.view == two.view
    assert one.view.jarvis == (Said("Hello", 100.0),)
    assert (one.view.state, one.view.notice) == (State.SPEAKING, "Quota low")
    assert one.view.asked is not None
    both.on_verdict(Verdict.APPROVED)
    assert one.view == two.view
    assert one.view.asked is None
