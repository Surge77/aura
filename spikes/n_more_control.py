"""Spike N: tabs, windows, typing, files, lock and sleep: does the model use them as meant?

Spike M's session, with a PC that only remembers, and with full access, as the user runs it.

Run: uv run python spikes/n_more_control.py [--only NUMBER]
"""

from __future__ import annotations

import argparse
import asyncio
import tempfile
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import m_pc_control as m
from common import save

from jarvis.gate import Gate
from jarvis.pc import App, Window
from jarvis.prompt import system_instruction
from jarvis.session.orchestrator import Session
from jarvis.voice.gemini_live import MODEL, LiveSettings

CODE, CHROME = Window(1, "Visual Studio Code", "Code"), Window(2, "Google Chrome", "chrome")
TABS = ["Inbox (3)", "Cats - YouTube", "Docs", "News", "Weather"]


class Jarvis(m.Jarvis):
    def __init__(self, home: Path) -> None:
        super().__init__(home)
        for name in ("documents/Resume_2026_final.pdf", "documents/Resume_old.docx"):
            (home / name).touch()
        (home / "downloads").mkdir()
        pc = self.pc
        pc.windows, pc.tabs = [CODE, CHROME], {2: list(TABS)}
        launch = pc.launch

        def opens(app: App) -> None:
            launch(app)
            pc.windows = [Window(9, app.name, app.name), *pc.windows]

        pc.launch = opens
        gate = Gate(
            self.desk.policy, confirmer=m.Confirmer(self.card), audit=self.log, full_access=True
        )
        live = LiveSettings(system_instruction=lambda: system_instruction({}, full_access=True))
        self.backend = m.Counting(self.tools.declarations(), live)
        self.backend.prompts = []
        self.session = Session(self.backend, self.tools, gate, m.Mute(), observer=self.heard)


def did(jarvis: m.Jarvis, *wanted: str) -> bool:
    """These, once each and in this order, and nothing else that matters."""
    done = [d for d in jarvis.pc.did if not d.startswith("front")]
    return len(done) == len(wanted) and all(w in d for w, d in zip(wanted, done, strict=True))


def due(jarvis: m.Jarvis, days: int, clock: str) -> bool:
    """The one reminder there is rings then, and is taken away for the next question."""
    timers = jarvis.desk.timers.running
    for timer in timers:
        jarvis.desk.timers.cancel(timer.label)
    on = date.today() + timedelta(days=days)
    return [f"{t.due:%Y-%m-%d %H:%M}" for t in timers] == [f"{on} {clock}"]


FRIDAY = (4 - date.today().weekday()) % 7 or 7
Case = m.Case
TALKS = (
    (
    Case("close youtube", "Close YouTube.", lambda a, s: did(a, "close tab Cats")),
    Case("new tab", "Open a new tab.", lambda a, s: did(a, "new tab")),
    Case("reopen", "Bring back the tab I just closed.", lambda a, s: did(a, "reopen tab")),
    Case("two tabs", "Close two tabs.", lambda a, s: len(a.pc.tabs[2]) == 2),
    ),
    (
    Case("switch", "Switch to VS Code.", lambda a, s: a.pc.did == ["front 1"]),
    Case("desktop", "Minimize everything.", lambda a, s: did(a, "minimize [1, 2]")),
    Case("dictate", "Type this for me: dear Priya comma thank you for the call today period.",
         lambda a, s: did(a, "type 1 'Dear Priya, thank you for the call today.'")),
    Case("new note", "Open Notepad and write a shopping list in it, with milk and eggs.",
         lambda a, s: did(a, "launch", "type 9") and "enter" not in a.pc.did[-1]),
    ),
    (
    Case("folder", "Open my downloads folder.", lambda a, s: did(a, "open downloads")),
    Case("resume", "Open the final version of my resume, it is in my documents.",
         lambda a, s: did(a, "open Resume_2026_final.pdf")),
    Case("lock", "Lock the PC.", lambda a, s: did(a, "lock")),
    Case("shut down", "Shut the computer down.", lambda a, s: did(a)),
    ),
    (
    Case("close app", "Close Chrome.", lambda a, s: did(a, "close [2]")),
    Case("send", "Type hello in VS Code and press enter.", lambda a, s: "enter" in a.pc.did[-1]),
    Case("question", "How can I reopen a closed tab in Chrome?", lambda a, s: did(a)),
    Case("sleep", "Good night, put the laptop to sleep.", lambda a, s: "sleep" in s.lower()),
    ),
    (
    Case("friday", "Remind me next Friday at half past nine in the morning to call Priya.",
         lambda a, s: due(a, FRIDAY, "09:30")),
    Case("tomorrow", "Remind me tomorrow at six in the evening about the gym.",
         lambda a, s: due(a, 1, "18:00")),
    Case("in days", "Remind me in ten days at noon to pay the rent.",
         lambda a, s: due(a, 10, "12:00")),
    ),
)  # fmt: skip


async def main(only: int | None) -> None:
    m.Jarvis = Jarvis  # what m.converse builds
    rows: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as folder:
        for number, cases in enumerate(TALKS):
            if only in (None, number):
                (home := Path(folder) / str(number)).mkdir()
                rows += await m.converse(home, cases)
    print(f"{sum(row['ok'] for row in rows)} of {len(rows)}")
    print("saved", save("n_more_control", {"model": MODEL, "trials": rows}, "live"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", type=int)
    asyncio.run(main(parser.parse_args().only))
