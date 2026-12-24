"""The documents point at files that exist, and the numbers at runs that were committed."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
PAGES = [ROOT / "README.md", ROOT / "CONTRIBUTING.md", *(ROOT / "docs").rglob("*.md")]
_LINK = re.compile(r"\]\((?!https?:|mailto:)([^)#\s]*)(?:#([^)\s]*))?\)")
_CODE = re.compile(r"```.*?```", re.DOTALL)
_RUN = re.compile(r"`([\w.-]+\.\d{8}T\d{6}\.json)`")
_HEADING = re.compile(r"^#+ (.+)$", re.MULTILINE)


def anchor(heading: str) -> str:
    """Like GitHub makes it from a heading."""
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def test_every_link_leads_somewhere() -> None:
    broken: list[str] = []
    for page in PAGES:
        for path, place in _LINK.findall(_CODE.sub("", page.read_text(encoding="utf-8"))):
            target = (page.parent / path).resolve() if path else page
            if not target.exists():
                broken.append(f"{page.name}: {path}")
            elif place and target.suffix == ".md":
                headings = _HEADING.findall(target.read_text(encoding="utf-8"))
                if place not in map(anchor, headings):
                    broken.append(f"{page.name}: {path}#{place}")
    assert broken == []


def test_every_number_comes_from_a_committed_run() -> None:
    page = (ROOT / "docs" / "NUMBERS.md").read_text(encoding="utf-8")
    runs = _RUN.findall(page)
    assert len(runs) >= 10
    assert [run for run in runs if not (ROOT / "bench" / "results" / run).exists()] == []
