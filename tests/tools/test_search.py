"""Searching the whole project: complete, small, and honest about what it did not search."""

from __future__ import annotations

import asyncio
import re
import threading
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from jarvis.policy import Policy
from jarvis.tokens import estimate_tokens
from jarvis.tools import scan, search
from jarvis.tools.base import Capability, ToolError
from jarvis.tools.fs import MAX_FILE_BYTES, PIECE_TOKENS
from jarvis.tools.search import SearchProject
from search_rig import FILES, git, run, write


@pytest.fixture
def project(tmp_path: Path) -> Path:
    write(tmp_path / "proj", FILES)
    return tmp_path / "proj"


async def test_every_file_and_line_that_has_it(project: Path) -> None:
    result = await run(project, "with_tax")
    assert result.untrusted
    assert result.output == (
        "[4 lines in 3 files; 3 files searched]\n"
        "README.md\n"
        "  1: Prices are shown With_Tax.\n"
        "src/tax.py\n"
        "  1: def with_tax(cents):\n"
        "src/total.py\n"
        "  1: from tax import with_tax\n"
        "  5: return with_tax(c)"
    )
    assert SearchProject.capability is Capability.READ


async def test_nothing_found_says_what_was_searched(project: Path) -> None:
    result = await run(project, "refund")
    assert result.output.startswith("No file contains 'refund' (3 files searched; not ")
    assert "by another name" in result.output  # it once said "no file sends mails" after "smtp"
    assert not result.error
    assert not result.untrusted  # there is nothing in it from the project


async def test_only_in_one_folder_or_file(project: Path) -> None:
    assert "in 2 files; 2 files searched" in (await run(project, "with_tax", "src")).output
    assert "in 1 file; 1 file searched" in (await run(project, "with_tax", "src/tax.py")).output


async def test_a_text_is_not_a_pattern(project: Path) -> None:
    assert (await run(project, "with.tax")).output.startswith("No file contains")
    assert "1 line in 1 file" in (await run(project, "with_tax(c)")).output


@pytest.mark.parametrize("said", ["with tax", "With-Tax", "withTax"])
async def test_a_name_as_it_was_heard(project: Path, said: str) -> None:
    result = await run(project, said)
    assert result.output.startswith(
        f"[nothing has exactly {said!r}, but this is close; 4 lines in 3 files"
    )


async def test_names_of_files_count_too(project: Path) -> None:
    result = await run(project, "total.py")
    assert result.output.startswith("No file contains 'total.py'")
    assert result.output.endswith("\nIn the names of files: src/total.py")
    assert result.untrusted


@pytest.mark.parametrize(
    ("line", "name"),
    [
        ('export { with_tax as gross } from "./tax";', "gross"),
        ("import { total, with_tax as gross } from './tax'", "gross"),
        ("    with_tax as gross,", "gross"),
        ("import shop.with_tax as wt", "wt"),
        ("use shop::with_tax as gross;", "gross"),
        ("export { with_tax as default };", None),
        ("except with_tax as exc:", None),
        ("price = with_tax as number", None),
    ],
)
async def test_another_name_for_it_is_pointed_out(
    project: Path, line: str, name: str | None
) -> None:
    write(project, {"src/index.ts": f"{line}\n"})
    output = (await run(project, "with_tax")).output
    hint = f"search for that too: {name} (by src/index.ts)\n"
    assert (hint in output) if name else ("Not complete" not in output)


async def test_many_files_are_all_named_with_fewer_lines_of_each(tmp_path: Path) -> None:
    write(tmp_path, {f"m{n:02}.py": "use(total)\n" * 20 for n in range(60)})
    result = await run(tmp_path, "total")
    assert result.output.startswith("[1200 lines in 60 files")
    assert all(f"\nm{n:02}.py (20 lines, the first 2)\n" in result.output for n in range(60))
    assert estimate_tokens(result.output) < PIECE_TOKENS * 1.1


async def test_more_files_than_there_is_room_for_are_counted(tmp_path: Path) -> None:
    write(tmp_path, {f"module_{n:03}.py": "use(total)\n" for n in range(250)})
    result = await run(tmp_path, "total")
    assert result.output.startswith("[250 lines in 250 files; 250 files searched]")
    shown = result.output.count("\nmodule_")
    assert f"... and {250 - shown} more files" in result.output
    assert estimate_tokens(result.output) < PIECE_TOKENS * 1.1


async def test_a_word_that_is_everywhere_ends_the_search(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(scan, "ENOUGH", 5)
    write(tmp_path, {f"module_{n:03}.py": "use(total)\n" for n in range(200)})
    result = await run(tmp_path, "total")
    found = re.match(
        r"\[\d+ lines in (\d+) files; (\d+) files searched; stopped before (\d+) more",
        result.output,
    )
    assert found
    hits, searched, left = map(int, found.groups())
    assert 5 <= hits == searched < 200
    assert searched + left == 200


async def test_a_long_line_is_shown_around_the_match(tmp_path: Path) -> None:
    write(tmp_path, {"app.min.js": "x" * 5000 + " findMe() " + "y" * 5000})
    result = await run(tmp_path, "findMe")
    assert " findMe() " in result.output
    assert len(result.output) < 400


async def test_the_part_of_a_file_that_is_too_long_is_owned_up_to(tmp_path: Path) -> None:
    write(tmp_path, {"big.log": "line\n" * (MAX_FILE_BYTES // 5 + 10) + "needle\n"})
    result = await run(tmp_path, "needle")
    assert "1 file searched; of 1 long ones only the first 512 kB" in result.output


async def test_out_of_time_says_how_much_is_missing(project: Path) -> None:
    listed = SearchProject(Policy(project), time_limit_s=0.0)
    git(project, "init", "-q")
    result = await listed.run({"text": "with tax"})
    assert "0 files searched; stopped before 3 more: search in one folder" in result.output


async def test_out_of_time_in_the_second_spelling_is_said_too(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first look got through, so it seemed complete."""
    looks = list[int]()

    def look(*args: Any) -> scan.Found:
        looks.append(1)
        if len(looks) == 2:
            args[3].stop()
        return scan.look(*args)

    monkeypatch.setattr("jarvis.tools.search.look", look)
    result = await run(project, "with tax")
    assert "0 files searched; stopped before 3 more" in result.output


async def test_out_of_time_while_listing_is_said_even_without_a_single_file(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def none(*_: object) -> list[str]:
        return []

    monkeypatch.setattr("jarvis.tools.search.files_in", none)
    result = await run(project, "with_tax", time_limit_s=0)
    assert "0 files searched; stopped before all files were even listed" in result.output


async def test_all_ignored_is_not_the_same_as_no_repository(tmp_path: Path) -> None:
    write(tmp_path, {".git/info/exclude": "*\n", "ignored.py": "with_tax\n"})
    git(tmp_path, "init", "-q")
    (tmp_path / ".git/info/exclude").write_text("*\n")
    assert "(0 files searched; not what git ignores" in (await run(tmp_path, "with_tax")).output


async def test_long_names_do_not_crowd_out_the_answer(tmp_path: Path) -> None:
    write(tmp_path, {f"total_{n:0180}.py": "total\n" * 9 for n in range(10)})
    result = await run(tmp_path, "total")
    assert estimate_tokens(result.output) <= PIECE_TOKENS + 100
    assert "In the names of files: total_" in result.output
    assert " more\n" in result.output


async def test_nobody_waits_for_a_search_that_was_called_off(project: Path) -> None:
    limit = scan.Limit(60)
    limit.stop()
    assert limit.reached
    assert scan.files_in(project, project, None, limit) == []


# --- arguments --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("args", "reason"),
    [
        ({}, "2 to 200 characters"),
        ({"text": " x "}, "2 to 200 characters"),
        ({"text": "x" * 201}, "2 to 200 characters"),
        ({"text": "one\ntwo"}, "a single line"),
        ({"text": "tax", "path": 5}, "must be text"),
        ({"text": "tax", "path": ".."}, "outside the project"),
        ({"text": "tax", "path": ".env"}, "may hold secrets"),
        ({"text": "tax", "path": "lib"}, "does not exist"),
    ],
)
async def test_what_makes_no_sense_is_explained(
    project: Path, args: dict[str, object], reason: str
) -> None:
    with pytest.raises(ToolError, match=reason):
        await SearchProject(Policy(project)).run(args)


async def test_the_voice_does_not_wait_for_it(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    threads: list[threading.Thread] = []

    def look(*_: object) -> scan.Found:
        threads.append(threading.current_thread())
        return scan.Found()

    monkeypatch.setattr(search, "look", look)
    await run(project, "refund")
    assert threads
    assert threads[0] is not threading.main_thread()


async def test_a_search_ends_with_the_turn_that_asked_for_it(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started, ended = threading.Event(), threading.Event()

    def look(_policy: object, _files: object, _pattern: object, limit: scan.Limit) -> scan.Found:
        started.set()
        while not limit.reached:
            time.sleep(0.001)
        ended.set()
        return scan.Found()

    monkeypatch.setattr(search, "look", look)
    asking = asyncio.create_task(run(project, "refund"))
    assert await asyncio.to_thread(started.wait, 5)
    asking.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asking
    assert await asyncio.to_thread(ended.wait, 5)


def test_all_kept_lines_can_be_shown() -> None:
    most: Sequence[int] = search._LINES_A_FILE  # pyright: ignore[reportPrivateUsage]
    assert max(most) == scan.KEPT_LINES
