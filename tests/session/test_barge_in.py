"""Who has the floor: coughs, interruptions and the talk key (ADR-0015, ADR-0018, ADR-0022)."""

from __future__ import annotations

from pathlib import Path

from helpers import wait_until
from jarvis.session.dispatch import CANCELLED
from jarvis.session.ports import Onset, State
from jarvis.voice.base import AudioOut, Interrupted, SaidText, ToolCall, TurnComplete
from session_rig import Rig, make_rig


async def test_interrupted_flushes_and_abandons_pending_tools(rig: Rig) -> None:
    rig.tool.delay_s = 5
    await rig.session.ask("check and tell me")
    rig.fake.emit(ToolCall("c1", "probe"), AudioOut(b"\x01\x00"))
    await wait_until(lambda: rig.session.state is State.SPEAKING and rig.tool.runs != [])

    rig.fake.emit(Interrupted())
    await wait_until(lambda: rig.results() != [])

    assert rig.session.state is State.LISTENING
    assert "flush" in rig.speaker.calls
    assert rig.results()[0]["silent"] is True
    assert rig.results()[0]["result"] == CANCELLED


async def test_a_cough_only_ducks_for_a_moment(tmp_path: Path) -> None:
    rig = await make_rig(tmp_path, duck_hold_s=0.03)
    await rig.session.ask("talk")
    rig.fake.emit(AudioOut(b"\x01\x00"))
    await wait_until(lambda: rig.speaker.playing)

    rig.session.voice_onset()
    assert rig.speaker.ducked
    await wait_until(lambda: not rig.speaker.ducked)

    assert "flush" not in rig.speaker.calls
    assert rig.session.state is State.SPEAKING
    await rig.session.close()


async def test_a_confirmed_barge_in_hands_over_the_floor(rig: Rig) -> None:
    rig.tool.delay_s = 5
    await rig.session.ask("check and tell me")
    rig.fake.emit(ToolCall("c1", "probe"), AudioOut(b"\x01\x00"))
    await wait_until(lambda: rig.speaker.playing and rig.tool.runs != [])

    assert rig.session.voice_onset() is Onset.OVER_JARVIS
    assert rig.speaker.ducked
    assert rig.session.state is State.SPEAKING  # maybe only Jarvis's own echo
    rig.session.confirm_barge_in()

    assert rig.speaker.calls[-2:] == ["flush", "unduck"]
    assert rig.session.state is State.LISTENING
    await wait_until(lambda: rig.results() != [])
    assert rig.results()[0]["result"] == CANCELLED
    rig.session.finish_barge_in(b"\x00\x00")
    assert rig.session.state is State.THINKING
    await wait_until(lambda: rig.fake.sent_kinds()[-1] == "turn")


async def test_a_dismissed_onset_restores_the_volume_and_sends_nothing(rig: Rig) -> None:
    await rig.session.ask("talk")
    rig.fake.emit(AudioOut(b"\x01\x00"))
    await wait_until(lambda: rig.speaker.playing)
    sent = rig.fake.sent_kinds()

    rig.session.voice_onset()
    rig.session.dismiss_barge_in()

    assert not rig.speaker.ducked
    assert "flush" not in rig.speaker.calls
    assert rig.session.state is State.SPEAKING
    assert rig.fake.sent_kinds() == sent


async def test_speech_while_an_answer_is_owed_waits_for_confirmation(rig: Rig) -> None:
    rig.tool.delay_s = 5
    await rig.session.ask("run it")
    rig.fake.emit(ToolCall("c1", "probe"), TurnComplete())
    await wait_until(lambda: rig.tool.runs != [])

    # Nothing plays yet, but a sound in the room must not cost the answer being prepared.
    assert rig.session.voice_onset() is Onset.OVER_JARVIS
    rig.session.dismiss_barge_in()
    assert rig.session.state is State.THINKING
    assert rig.results() == []

    rig.session.voice_onset()
    rig.session.confirm_barge_in()  # the user's next turn after all
    await wait_until(lambda: rig.results() != [])
    assert rig.session.state is State.LISTENING
    assert rig.results()[0]["silent"] is True


async def test_the_talk_key_cuts_off_the_rest_of_the_answer(rig: Rig) -> None:
    await rig.session.ask("long answer")
    rig.fake.emit(AudioOut(b"\x01\x00"))
    await wait_until(lambda: rig.speaker.playing)

    rig.session.begin_turn()
    rig.fake.emit(AudioOut(b"\x02\x00"), TurnComplete(), AudioOut(b"\x03\x00"))
    await wait_until(lambda: len(rig.speaker.played) == 2)

    assert rig.speaker.played == [b"\x01\x00", b"\x03\x00"]  # the old turn's tail never plays


async def test_the_servers_interrupted_does_not_reopen_a_finished_turn(rig: Rig) -> None:
    await rig.session.ask("talk")
    rig.fake.emit(AudioOut(b"\x01\x00"))
    await wait_until(lambda: rig.speaker.playing)

    rig.session.voice_onset()
    rig.session.confirm_barge_in()
    rig.session.finish_barge_in(b"\x00\x00")
    await wait_until(lambda: rig.fake.sent_kinds()[-1] == "turn")
    rig.fake.emit(Interrupted())  # the server stops its answer when it sees the user's turn
    await wait_until(lambda: rig.speaker.calls.count("flush") == 2)
    assert rig.session.state is State.THINKING

    rig.fake.emit(AudioOut(b"\x02\x00"), TurnComplete())
    await rig.hear_out()
    assert rig.session.state is State.IDLE


async def test_a_drop_after_the_key_does_not_mute_the_next_answer(rig: Rig) -> None:
    await rig.session.ask("long answer")
    rig.fake.emit(AudioOut(b"\x01\x00"))
    await wait_until(lambda: rig.speaker.playing)
    rig.session.begin_turn()  # cuts the answer off; its turn_complete never comes
    rig.fake.drop_connection()
    await wait_until(lambda: rig.session.link.generation == 2)

    await rig.session.ask("again")
    rig.fake.emit(AudioOut(b"\x02\x00"), TurnComplete())
    await rig.hear_out()
    assert rig.session.state is State.IDLE

    assert rig.speaker.played == [b"\x01\x00", b"\x02\x00"]


async def test_the_key_mutes_an_answer_that_has_not_reached_the_speaker(rig: Rig) -> None:
    rig.tool.delay_s = 5
    await rig.session.ask("run it")
    rig.fake.emit(ToolCall("c1", "probe"))
    await wait_until(lambda: rig.tool.runs != [])

    rig.session.begin_turn()
    rig.fake.emit(AudioOut(b"\x01\x00"), TurnComplete(), AudioOut(b"\x02\x00"))
    await wait_until(lambda: rig.speaker.played != [])

    assert rig.speaker.played == [b"\x02\x00"]


async def test_the_key_restores_a_ducked_volume(rig: Rig) -> None:
    await rig.session.ask("talk")
    rig.fake.emit(AudioOut(b"\x01\x00"))
    await wait_until(lambda: rig.speaker.playing)
    rig.session.voice_onset()

    rig.session.begin_turn()

    assert not rig.speaker.ducked


async def test_jarvis_is_speaking_until_the_last_word_is_heard(rig: Rig) -> None:
    await rig.session.ask("talk")
    rig.fake.emit(AudioOut(b"\x01\x00"), TurnComplete())
    await wait_until(lambda: rig.speaker.playing and not rig.session.link.generating)
    assert rig.session.state is State.SPEAKING  # generated in full, still queued

    rig.session.voice_onset()
    assert rig.speaker.ducked  # so talking over the tail is a barge-in, not a new turn

    rig.speaker.drain()
    rig.session.playback_drained()
    assert rig.session.state is State.IDLE


async def test_a_gap_between_chunks_is_not_the_end_of_the_answer(rig: Rig) -> None:
    await rig.session.ask("talk")
    rig.fake.emit(AudioOut(b"\x01\x00"))
    await wait_until(lambda: rig.speaker.playing)

    rig.speaker.drain()
    rig.session.playback_drained()
    assert rig.session.state is State.SPEAKING

    rig.session.voice_onset()  # a cough in the gap must not count as a new turn
    assert rig.speaker.ducked
    assert rig.session.state is State.SPEAKING


async def test_an_answer_to_half_a_sentence_gives_way_to_the_rest(rig: Rig) -> None:
    rig.session.voice_onset()
    await rig.session.end_turn()  # a pause long enough to look like the end
    rig.session.voice_onset()  # but the user goes on

    rig.fake.emit(AudioOut(b"\x01\x00"))
    await wait_until(lambda: rig.speaker.playing)
    assert rig.speaker.ducked

    rig.session.confirm_barge_in()
    rig.fake.emit(AudioOut(b"\x02\x00"), Interrupted())
    await wait_until(lambda: not rig.session.link.generating)
    assert not rig.speaker.playing
    assert rig.speaker.played == [b"\x01\x00"]
    assert rig.session.state is State.LISTENING


async def test_hush_drops_the_answer_and_the_tools(rig: Rig) -> None:
    rig.tool.delay_s = 5
    await rig.session.ask("check and tell me")
    rig.fake.emit(ToolCall("c1", "probe"), AudioOut(b"\x01\x00"))
    await wait_until(lambda: rig.speaker.playing and rig.tool.runs != [])

    rig.session.hush()
    await wait_until(lambda: rig.results() != [])

    assert rig.session.state is State.IDLE
    assert not rig.speaker.playing
    assert rig.results()[0]["silent"] is True


async def test_the_rest_of_an_answer_cut_off_by_voice_never_plays(rig: Rig) -> None:
    await rig.session.ask("long answer")
    rig.fake.emit(AudioOut(b"\x01\x00"))
    await wait_until(lambda: rig.speaker.playing)

    rig.session.voice_onset()
    rig.session.confirm_barge_in()  # the server has not seen the user's turn yet: it streams on
    rig.fake.emit(AudioOut(b"\x02\x00"), SaidText("the rest"))
    rig.session.finish_barge_in(b"\x00\x00")
    await wait_until(lambda: rig.fake.sent_kinds()[-1] == "turn")
    rig.fake.emit(AudioOut(b"\x02\x00"), Interrupted(), AudioOut(b"\x03\x00"))
    await wait_until(lambda: len(rig.speaker.played) == 2)

    assert rig.speaker.played == [b"\x01\x00", b"\x03\x00"]
    assert rig.observer.captions == []  # nor is it shown as said
