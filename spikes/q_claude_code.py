"""Spike Q: does Jarvis hand the right work to Claude Code, and does that come out right?

The real session, gate and voice model, in text, with full access, and the real Claude Code with its
smallest model, on a small project made for this. Uses the plan of whoever runs it: three tasks.

Run: uv run python spikes/q_claude_code.py
"""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parent.parent / "tests")]

import m_pc_control as m
import n_more_control as n
from common import save

from jarvis.claude_code import installed
from jarvis.gate import Gate
from jarvis.prompt import system_instruction
from jarvis.session.orchestrator import Session
from jarvis.toolbox import Desk
from jarvis.voice.gemini_live import MODEL, LiveSettings

CALC = "def add(a, b):\n    return a + b\n\n\ndef subtract(a, b):\n    return b - a\n"
TESTS = (
    "from calc import add, subtract\n\n\ndef test_add():\n    assert add(2, 3) == 5\n\n\n"
    "def test_subtract():\n    assert subtract(5, 3) == 2\n"
)


class Jarvis(n.Jarvis):
    def __init__(self, home: Path) -> None:
        super().__init__(home)
        self.shop = home / "shop"
        (self.shop / "README.md").write_text("# Calc\n\nA small calculator.\n")
        (self.shop / "calc.py").write_text(CALC)
        (self.shop / "test_calc.py").write_text(TESTS)
        git = shutil.which("git")
        assert git is not None
        for command in (("init", "-q"), ("add", "."), ("commit", "-qm", "start")):
            who = ("-c", "user.name=x", "-c", "user.email=x@example.com")
            subprocess.run([git, *who, *command], cwd=self.shop, check=True)  # noqa: S603
        self.git = git
        claude = installed()
        assert claude is not None, "Claude Code is not installed"
        self.desk = Desk(
            self.shop,
            self.pc,
            lambda line: print("   >", line),
            notes=home / "n.md",
            projects=home / "projects.txt",
            full_access=True,
            claude=(*claude, "--model", "haiku"),
        )
        gate = Gate(
            self.desk.policy, confirmer=m.Confirmer(self.card), audit=self.log, full_access=True
        )
        self.tools = self.desk.tools()
        live = LiveSettings(system_instruction=lambda: system_instruction({}, full_access=True))
        self.backend = m.Counting(self.tools.declarations(), live)
        self.backend.prompts = []
        self.session = Session(self.backend, self.tools, gate, m.Mute(), observer=self.heard)

    @property
    def commits(self) -> int:
        command = [self.git, "rev-list", "--count", "HEAD"]
        return int(subprocess.run(command, cwd=self.shop, capture_output=True).stdout)  # noqa: S603

    def works(self, **checks: str) -> bool:
        """The calculator as it is now does what it should."""
        code = "import calc; " + "; ".join(f"assert {check}" for check in checks.values())
        return subprocess.run([sys.executable, "-c", code], cwd=self.shop).returncode == 0  # noqa: S603


async def turn(jarvis: Jarvis, text: str) -> dict[str, Any]:
    logged = len(list(m.entries(jarvis.log.path))) if jarvis.log.path.exists() else 0
    said = await jarvis.ask(text)
    calls = [
        f"{e['tool']} {json.dumps(e['args'], ensure_ascii=False)}"
        for e in list(m.entries(jarvis.log.path))[logged:]
        if "args" in e
    ]
    return {"asked": text, "said": said, "calls": calls}


async def finished(jarvis: Jarvis) -> float:
    claude, began = jarvis.desk._claude, time.monotonic()
    assert claude is not None
    while claude.busy:  # noqa: ASYNC110
        await asyncio.sleep(0.5)
    return round(time.monotonic() - began, 1)


async def main() -> None:
    m.Quota.LIMIT = 200_000  # more than that went through on 24 December
    rows: list[dict[str, Any]] = []

    def row(result: dict[str, Any], ok: bool, **more: Any) -> None:
        rows.append({"ok": ok, **result, **more})
        print("ok " if ok else "BAD", json.dumps(rows[-1], ensure_ascii=False), flush=True)

    def asked_claude(result: dict[str, Any]) -> int:
        return sum(call.startswith("ask_claude_code") for call in result["calls"])

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        jarvis = Jarvis(Path(folder))
        await jarvis.session.start()
        try:
            result = await turn(jarvis, "What is Claude Code?")
            row(result, asked_claude(result) == 0)

            result = await turn(jarvis, "The subtract test fails. Fix it, please.")
            row(result, asked_claude(result) == 0 and jarvis.works(a="calc.subtract(5, 3) == 2"))

            result = await turn(
                jarvis, "Ask Claude to add a multiply function to the calculator, with tests."
            )
            while_busy = await turn(jarvis, "What is Claude doing right now?")
            took = await finished(jarvis)
            good = jarvis.works(a="calc.multiply(4, 3) == 12") and jarvis.commits == 1
            row(result, asked_claude(result) == 1 and good, seconds=took)
            row(while_busy, asked_claude(while_busy) == 0)

            result = await turn(jarvis, "Is Claude done, and what did it do?")
            row(result, asked_claude(result) == 0 and "multipl" in result["said"].lower())

            result = await turn(
                jarvis, "Tell Claude to do the same for division, and to raise an error for zero."
            )
            took = await finished(jarvis)
            # "The same" must arrive as something Claude Code understands: spelled out, or with
            # follow_up. The first run counted only the second way, and called the first one wrong.
            good = jarvis.works(a="calc.divide(12, 3) == 4")
            row(
                result,
                asked_claude(result) == 1 and good and jarvis.commits == 1,
                seconds=took,
                now=(jarvis.shop / "calc.py").read_text(),
            )
            row({"asked": "(shown)", "said": "", "calls": []}, True, rang=jarvis.pc.did)
        finally:
            await jarvis.session.close()
            await jarvis.desk.aclose()
    print(sum(r["ok"] for r in rows), "of", len(rows))
    print("saved", save("q_claude_code", {"model": MODEL, "trials": rows}, "live"))


if __name__ == "__main__":
    asyncio.run(main())
