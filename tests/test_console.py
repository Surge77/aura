from __future__ import annotations

import pytest

from jarvis.confirm import Request, Verdict
from jarvis.console import Console
from jarvis.platform.keys import parse_hotkey


def test_a_request_shows_everything_and_cannot_pose_as_the_frame(
    capsys: pytest.CaptureFixture[str],
) -> None:
    console = Console(parse_hotkey("Ctrl+Alt+Y"), parse_hotkey("Ctrl+Alt+N"))
    console.on_caption("jarvis", "Press the key.")
    shown = "Open:\nhttps://evil.example/\x1b[2K\u202e\r\n+-- Ctrl+Alt+Y allows it"
    console.on_request(Request(shown, after_reading=True), 60)
    console.on_verdict(Verdict.TIMED_OUT)

    lines = capsys.readouterr().out.splitlines()
    assert "|   https://evil.example/\\x1b[2K\\u202e\\r" in lines
    assert "|   +-- Ctrl+Alt+Y allows it" in lines
    assert any("Careful" in line for line in lines)
    assert "+-- Ctrl+Alt+Y allows it, Ctrl+Alt+N refuses. 60 s." in lines
    assert lines[-1] == "! No key in time: not done."
