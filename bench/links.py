"""Does Traverse help Jarvis? Eight questions about what uses what, with it and without (ADR-0031),
and four about where something is, for the search over all files (ADR-0034).

One made-up TypeScript project of 26 source files (bench/repos/books), with what makes such
questions hard: names that are passed on under another name, files that are only reached through
others, and an old function with the same name. Each question is a conversation of its own
(tasks.converse), first without Traverse and then with it. An answer is right if it names all that
links.jsonl asks for, and does not name what is wrong in a sentence without a "not".

Run: JARVIS_TRAVERSE=<path of traverse.js> uv run python bench/links.py
     [--trials N] [--only ID] [--save] [--redo FILE]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import statistics
import sys
import tempfile
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
sys.path[:0] = [str(HERE), str(HERE.parent / "tests")]

from deictic import Meter
from jarvis.tools.structure import VARIABLE, traverse
from jarvis.voice.gemini_live import MODEL
from tasks import NO_END, converse

_SENTENCE = re.compile(r"(?<=[.!?;])\s+")  # not after the dot of "cart.ts"
_DENIED = re.compile(r"\b(?:not|no|nothing|never|unaffected|without|except)\b|n't\b", re.IGNORECASE)


def right(case: Mapping[str, Any], said: str) -> bool:
    claimed = " ".join(part for part in _SENTENCE.split(said) if not _DENIED.search(part))
    return all(re.search(fact, said, re.IGNORECASE) for fact in case["has"]) and not any(
        re.search(wrong, claimed, re.IGNORECASE) for wrong in case["wrong"]
    )


def summary(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """What was cut off says nothing about Jarvis, and is left out."""
    ended = [row for row in rows if row["problem"] in ("", NO_END)]
    if not ended:
        return {"asked": 0}
    return {
        "asked": len(ended),
        "right": sum(row["ok"] for row in ended),
        "no_end": sum(row["problem"] == NO_END for row in ended),
        "used_search": sum(any(c.startswith("search_") for c in r["calls"]) for r in ended),
        "used_code_links": sum(any(c.startswith("code_links") for c in r["calls"]) for r in ended),
        "median_seconds": round(statistics.median(row["seconds"] for row in ended), 1),
        "median_calls": statistics.median(len(row["calls"]) for row in ended),
        "median_prompt_tokens": round(statistics.median(sum(r["prompt_tokens"]) for r in ended)),
    }


async def main(trials: int, only: str | None, save: bool, earlier: list[dict[str, Any]]) -> None:
    command = traverse(os.environ)
    if command is None:
        sys.exit(f"{VARIABLE} is not set")
    lines = (HERE / "links.jsonl").read_text(encoding="utf-8").splitlines()
    rows = [row for row in earlier if row["problem"] in ("", NO_END)]
    done = {(row["trial"], row["id"], row["traverse"]) for row in rows}
    meter = Meter()
    for trial in range(trials):
        for case in map(json.loads, lines):
            for used in (False, True):
                if (trial, case["id"], used) in done or only not in (None, case["id"]):
                    continue
                with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
                    row = await converse(case, Path(home), meter, command if used else None)
                said = row.pop("output").split("\n== ")[0]
                ok = right(case, said) and not row["problem"]
                rows.append({"trial": trial, "traverse": used, "ok": ok})
                rows[-1] |= {**row, "said": said}
                print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
    count = {
        f"{category}, {name}": summary(
            [row for row in rows if row["traverse"] is used and row["category"] == category]
        )
        for category in ("links", "find")
        for name, used in (("without", False), ("with", True))
    }
    print(json.dumps(count, indent=1))
    if save:
        stamp = datetime.now().astimezone().strftime("%Y%m%dT%H%M%S")
        file = HERE / "results" / f"links.text.{stamp}.json"
        result = {"model": MODEL, **count, "trials": rows}
        text = json.dumps(result, indent=1, ensure_ascii=False)
        file.write_text(text, encoding="utf-8", newline="\n")
        print("saved", file.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=1)
    parser.add_argument("--only")
    parser.add_argument("--save", action="store_true")
    parser.add_argument("--redo", type=Path, help="a saved run: ask again what is missing in it")
    options = parser.parse_args()
    saved: list[dict[str, Any]] = []
    if options.redo:
        saved = json.loads(options.redo.read_text(encoding="utf-8"))["trials"]
    asyncio.run(main(options.trials, options.only, options.save, saved))
