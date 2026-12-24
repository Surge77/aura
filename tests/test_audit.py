from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest

from jarvis.audit import AuditError, AuditLog, default_path, entries, verify


@pytest.fixture
def log(tmp_path: Path) -> AuditLog:
    log = AuditLog(tmp_path / "deep" / "audit.jsonl")
    for n in range(4):
        log.append("allowed", tool="read_file", args={"path": f"{n}.py", "find": 'a "prev": "x"\n'})
    return log


def lines(log: AuditLog) -> list[str]:
    return log.path.read_text(encoding="utf-8").splitlines()


def rewrite(log: AuditLog, kept: list[str]) -> None:
    log.path.write_text("".join(f"{line}\n" for line in kept), encoding="utf-8")


def test_what_was_logged_can_be_read_and_verified(log: AuditLog) -> None:
    AuditLog(log.path).append("approved", durable=True, tool="open_link")  # another run

    report = verify(log.path)
    assert (report.lines, report.problems) == (5, [])
    logged = list(entries(log.path))
    assert logged[2]["args"]["path"] == "2.py"
    assert logged[4]["event"] == "approved"
    assert logged[4]["prev"] == logged[3]["hash"]


def test_an_edited_line_is_found(log: AuditLog) -> None:
    rewrite(log, [line.replace("1.py", "9.py") for line in lines(log)])
    assert verify(log.path).problems == ["line 2 was changed"]


def test_the_last_line_is_covered_too(log: AuditLog) -> None:
    rewrite(log, [line.replace("3.py", "9.py") for line in lines(log)])
    assert verify(log.path).problems == ["line 4 was changed"]


@pytest.mark.parametrize(
    ("order", "line"), [([0, 2, 3], 2), ([1, 2, 3], 1), ([0, 1, 1, 2, 3], 3), ([0, 2, 1, 3], 2)]
)
def test_missing_repeated_and_moved_lines_are_found(
    log: AuditLog, order: list[int], line: int
) -> None:
    old = lines(log)
    rewrite(log, [old[n] for n in order])
    assert verify(log.path).problems[0] == f"lines are missing or were added before line {line}"


def test_a_line_cut_off_by_a_crash_is_reported_and_the_log_goes_on(log: AuditLog) -> None:
    log.path.write_bytes(log.path.read_bytes()[:-40])
    log.append("start")
    log.append("start")

    report = verify(log.path)
    assert report.problems == ["line 4 is damaged"]
    assert report.lines == 6
    assert [e["event"] for e in entries(log.path)] == ["allowed"] * 3 + ["start"] * 2


def test_a_damaged_last_line_cannot_be_swapped_afterwards(log: AuditLog) -> None:
    log.path.write_bytes(log.path.read_bytes()[:-40])
    log.append("start")
    rewrite(log, [line if n != 3 else "{}" for n, line in enumerate(lines(log))])
    assert len(verify(log.path).problems) == 2


def test_two_writers_make_one_chain(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"

    def write() -> None:
        log = AuditLog(path)
        for _ in range(40):
            log.append("allowed", tool="list_dir")

    writers = [threading.Thread(target=write) for _ in range(2)]
    for writer in writers:
        writer.start()
    for writer in writers:
        writer.join()

    report = verify(path)
    assert (report.lines, report.problems) == (80, [])


def test_a_long_last_line_is_found_again(tmp_path: Path) -> None:
    log = AuditLog(tmp_path / "audit.jsonl")
    log.append("allowed", args="x" * 60_000)
    log.append("allowed")
    assert verify(log.path).problems == []


def test_a_log_that_cannot_be_written_or_read_is_explained(tmp_path: Path) -> None:
    with pytest.raises(AuditError, match="Cannot write the log"):
        AuditLog(tmp_path).append("start")  # a folder
    with pytest.raises(AuditError, match="Cannot read the log"):
        verify(tmp_path)
    assert verify(tmp_path / "none.jsonl").lines == 0


def test_nothing_in_a_value_can_start_a_new_line(tmp_path: Path) -> None:
    log = AuditLog(tmp_path / "audit.jsonl")
    log.append("allowed", args={"path": 'a\n{"event": "approved"}\r\u2028\u202e'})
    assert len(lines(log)) == 1
    assert json.loads(lines(log)[0])["args"]["path"].startswith("a\n{")


def test_it_lives_in_the_users_local_folder(tmp_path: Path) -> None:
    assert default_path({"LOCALAPPDATA": str(tmp_path)}) == tmp_path / "jarvis" / "audit.jsonl"
    assert default_path({}).is_relative_to(Path.home())
