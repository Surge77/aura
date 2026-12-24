"""What `jarvis talk` prints: states, captions, notices, and the requests for the approval key."""

from __future__ import annotations

from jarvis.confirm import Request, Verdict
from jarvis.platform.keys import HotkeySpec
from jarvis.session.ports import State

_BELL = "\a"  # the terminal may be behind another window: it sounds, or flashes in the taskbar
VERDICTS = {
    Verdict.APPROVED: "Allowed.",
    Verdict.DENIED: "Refused.",
    Verdict.TIMED_OUT: "No key in time: not done.",
    Verdict.WITHDRAWN: "Withdrawn: not done.",
}


class Console:
    def __init__(self, approve: HotkeySpec, deny: HotkeySpec) -> None:
        self._keys = approve, deny
        self._speaker: str | None = None  # whose caption line is open

    def on_state(self, state: State) -> None:
        self._line(f"[{state}]")

    def on_notice(self, text: str) -> None:
        self._line(f"! {text}")

    def on_caption(self, who: str, text: str) -> None:
        if who != self._speaker:
            self._line(f"{who}: ", end="")
            self._speaker = who
        print(text, end="", flush=True)

    def on_request(self, request: Request, timeout_s: float) -> None:
        approve, deny = self._keys
        self._line(f"{_BELL}\n+-- Jarvis needs your key")
        for line in request.shown.split("\n"):  # each one marked, so none can pose as the frame
            self._line(f"|   {visible(line)}")
        if request.after_reading:
            self._line("|   Careful: it read a file or your screen first. Did YOU ask for this?")
        self._line(f"+-- {approve} allows it, {deny} refuses. {timeout_s:g} s.")

    def on_verdict(self, verdict: Verdict) -> None:
        self._line(f"! {VERDICTS[verdict]}")

    def _line(self, text: str, end: str = "\n") -> None:
        if self._speaker is not None:
            print()
            self._speaker = None
        print(text, end=end, flush=True)


def visible(text: str) -> str:
    """Control and direction characters written out: they could hide or reorder what is shown."""
    return "".join(c if c.isprintable() else c.encode("unicode_escape").decode() for c in text)
