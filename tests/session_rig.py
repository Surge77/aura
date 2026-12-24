"""A whole session against the scripted backend, for the orchestrator's tests."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from helpers import RecordingObserver, RecordingSpeaker, ScriptedTool, wait_until
from jarvis.gate import Gate
from jarvis.policy import Policy
from jarvis.session.events import LinkSettings, LinkState
from jarvis.session.orchestrator import Session
from jarvis.session.settings import SessionSettings
from jarvis.tools.base import ToolRegistry
from jarvis.voice.fake import FakeBackend

LINK = LinkSettings(backoff_s=(0.01,), poll_s=0.005)


@dataclass
class Rig:
    session: Session
    fake: FakeBackend
    speaker: RecordingSpeaker
    observer: RecordingObserver
    tool: ScriptedTool

    def results(self) -> list[dict[str, object]]:
        return [s.payload for s in self.fake.sent if s.kind == "tool_result"]

    async def hear_out(self) -> None:
        """The model's turn arrives in full and its speech plays to the end."""
        await wait_until(lambda: self.speaker.playing and not self.session.link.generating)
        self.speaker.drain()
        self.session.playback_drained()


async def make_rig(tmp_path: Path, gate: Gate | None = None, **settings: float) -> Rig:
    fake, speaker, observer = FakeBackend(), RecordingSpeaker(), RecordingObserver()
    tool = ScriptedTool()
    registry = ToolRegistry()
    registry.register(tool)
    session = Session(
        fake,
        registry,
        gate or Gate(Policy(tmp_path)),
        speaker,
        observer=observer,
        settings=SessionSettings(**settings),  # type: ignore[arg-type]
        link_settings=LINK,
    )
    await session.start()
    await wait_until(lambda: session.link.state is LinkState.READY)
    return Rig(session, fake, speaker, observer, tool)
