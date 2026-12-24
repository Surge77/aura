from __future__ import annotations

from typing import Any

import pytest

from jarvis.latency import END_SILENCE_MS, barge_ins, describe, percentile, stats, summary, turns


def r(ms: float, event: str, **fields: Any) -> dict[str, Any]:
    return {"ms": ms, "event": event, **fields}


def test_percentile_is_nearest_rank() -> None:
    values = [float(v) for v in range(1, 51)]

    assert percentile(values, 50) == 25
    assert percentile(values, 95) == 48
    assert percentile([7.0], 95) == 7
    with pytest.raises(ValueError, match="no values"):
        percentile([], 50)


def test_stats_skip_missing_values() -> None:
    assert stats([None, None]) is None
    assert stats([3.0, None, 1.0]) == {"n": 2, "p50": 1.0, "p95": 3.0, "min": 1.0, "max": 3.0}


def test_a_bench_turn_is_timed_from_the_true_end_of_speech() -> None:
    found = turns(
        [
            r(1000, "speech_end"),
            r(1400, "end_turn"),
            r(1900, "tool_call", name="list_dir"),
            r(2100, "first_audio"),
            r(2150, "first_sound"),
            r(2600, "first_audio"),  # marked once per answer, but only the first counts
            r(3000, "turn_complete"),
        ]
    )

    assert len(found) == 1
    turn = found[0]
    assert turn.to_first_audio_ms == 1100
    assert turn.to_first_sound_ms == 1150
    assert turn.tools == ["list_dir"]


def test_a_live_turn_estimates_the_end_of_speech_from_the_detector() -> None:
    (turn,) = turns([r(1400, "end_turn"), r(2000, "first_audio")])

    assert turn.speech_end_ms is None
    assert turn.to_first_audio_ms == 600 + END_SILENCE_MS
    assert turn.to_first_sound_ms is None


def test_audio_after_a_finished_answer_is_not_the_next_turns() -> None:
    found = turns(
        [
            r(0, "first_audio"),  # before any turn: ignored
            r(10, "end_turn"),
            r(500, "first_audio"),
            r(900, "interrupted"),
            r(950, "first_sound"),  # nobody's: the answer was cut off
            r(2000, "end_turn"),
        ]
    )

    assert [t.first_sound_ms for t in found] == [None, None]
    assert found[1].first_audio_ms is None


def test_a_short_answer_complete_before_it_sounds_still_counts() -> None:
    (turn,) = turns(
        [
            r(0, "speech_end"),
            r(400, "end_turn"),
            r(600, "first_audio"),
            r(601, "turn_complete"),
            r(610, "first_sound"),
            r(700, "first_sound"),  # after a pause in the same answer
        ]
    )

    assert turn.to_first_sound_ms == 610


def test_a_tool_turn_stays_open_through_its_turn_complete_before_audio() -> None:
    (turn,) = turns(
        [
            r(0, "end_turn"),
            r(300, "tool_call", name="git_status"),
            r(310, "turn_complete"),
            r(800, "first_audio"),
        ]
    )

    assert turn.first_audio_ms == 800


def test_barge_in_runs_from_onset_over_speech_to_leaving_speaking() -> None:
    found = barge_ins(
        [
            r(0, "voice_onset"),  # not over speech
            r(100, "state", state="speaking"),
            r(500, "voice_onset"),
            r(600, "voice_onset"),  # the same barge-in
            r(1300, "state", state="listening"),
            r(2000, "state", state="speaking"),
            r(2500, "barge_in"),  # marked by the bench
        ]
    )

    assert [b.to_silent_ms for b in found] == [800, None]


def test_summary_splits_turns_with_and_without_tools() -> None:
    records = [
        r(0, "speech_end"),
        r(400, "end_turn"),
        r(900, "first_audio"),
        r(950, "first_sound"),
        r(1000, "turn_complete"),
        r(2000, "speech_end"),
        r(2400, "end_turn"),
        r(2500, "tool_call", name="read_file"),
        r(4000, "first_audio"),
        r(4050, "first_sound"),
        r(4100, "turn_complete"),
        r(5000, "speech_end"),
        r(5400, "end_turn"),
    ]

    result = summary(records)

    assert result["turns"] == 3
    assert result["unanswered"] == 1
    assert result["speech_end_measured"] is True
    assert result["to_first_sound_no_tool_ms"] == stats([950.0])
    assert result["to_first_sound_with_tool_ms"] == stats([2050.0])
    assert result["barge_in_to_silent_ms"] is None
    text = describe(result)
    assert "turns 3 (unanswered 1)" in text
    assert "estimated" not in text
    assert "to_first_sound_ms" in text


def test_describe_says_when_the_end_of_speech_is_estimated() -> None:
    text = describe(summary([r(0, "end_turn"), r(900, "first_audio")]))

    assert "estimated" in text


def test_the_old_answers_audio_is_not_the_answer_to_an_interruption() -> None:
    (turn,) = turns(
        [
            r(0, "speech_end"),
            r(400, "end_turn", whole=True),
            r(410, "first_audio"),  # of the answer being interrupted
            r(500, "interrupted"),
            r(900, "first_audio"),
            r(950, "first_sound"),
        ]
    )

    assert turn.to_first_audio_ms == 900
    assert turn.to_first_sound_ms == 950


def test_a_turn_sent_a_second_time_is_timed_from_the_first() -> None:
    records = [
        r(0, "speech_end"),
        r(400, "end_turn"),
        r(1900, "end_turn", whole=True),
        r(7600, "first_audio"),
        r(7650, "first_sound"),
        r(8300, "interrupted"),  # the server answers both
        r(8700, "first_audio"),
        r(8750, "first_sound"),
    ]
    (turn,) = turns(records)
    assert (turn.to_first_audio_ms, turn.to_first_sound_ms) == (7600, 7650)


def test_an_interruption_of_an_unanswered_question_is_a_turn_of_its_own() -> None:
    records = [
        r(0, "speech_end"),
        r(400, "end_turn"),
        r(1000, "barge_in_confirmed"),
        r(2000, "end_turn", whole=True),
        r(2900, "first_audio"),
        r(3500, "end_turn", whole=True),  # answered: not the same words once more
    ]
    assert [turn.end_turn_ms for turn in turns(records)] == [400, 2000, 3500]


def test_a_dismissed_onset_is_no_barge_in_unless_the_bench_knows_better() -> None:
    noise = [r(0, "state", state="speaking"), r(10, "voice_onset"), r(20, "barge_in_dismissed")]
    end = [r(9000, "state", state="idle")]
    assert barge_ins(noise + end) == []

    real = [r(30, "voice_onset"), r(500, "state", state="listening")]
    assert [b.to_silent_ms for b in barge_ins(noise + real)] == [470]

    marked = [r(0, "state", state="speaking"), r(5, "barge_in"), *noise[1:], *real]
    assert [b.to_silent_ms for b in barge_ins(marked)] == [495]
