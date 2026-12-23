"""What AURA's tools work on, and the tools themselves, for `aura talk` and the test benches."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from aura.notes import Notes
from aura.pc import Pc
from aura.policy import Policy
from aura.projects import Projects
from aura.timers import Timer, Timers
from aura.tools.apps import CloseApp, OpenApp, StartMenu
from aura.tools.base import Tool, ToolRegistry
from aura.tools.create import CreateFile
from aura.tools.edit import EditFile
from aura.tools.edit_and_test import EditAndTest
from aura.tools.fs import ListDir, ReadFile
from aura.tools.git import GitStatus
from aura.tools.notes import Forget, Remember
from aura.tools.pc import PcStatus, Sound
from aura.tools.project import SwitchProject
from aura.tools.search import SearchProject
from aura.tools.structure import CodeLinks
from aura.tools.tests import RunTests
from aura.tools.timer import CancelTimer, SetTimer
from aura.tools.web import OpenLink


def read_only_tools(policy: Policy) -> ToolRegistry:
    registry = ToolRegistry()
    for tool in (ListDir(policy), ReadFile(policy), SearchProject(policy), GitStatus(policy)):
        registry.register(tool)
    return registry


class Desk:
    """One user's project, notes, timers and PC. `announce` shows them what AURA did."""

    def __init__(
        self,
        root: Path,
        pc: Pc,
        announce: Callable[[str], None],
        *,
        notes: Path,
        projects: Path,
        traverse: Sequence[str] | None = None,
    ) -> None:
        self._pc = pc
        self._announce = announce
        self._own_files = (notes, projects)
        self.policy = Policy(root)
        self.notes = Notes(notes, root)
        self.projects = Projects(projects, root, self._switched)
        self.timers = Timers(self._ring)
        self.menu = StartMenu(pc)
        self._links = CodeLinks(self.policy, traverse) if traverse else None

    def tools(self) -> ToolRegistry:
        pc, say = self._pc, self._announce
        registry = read_only_tools(self.policy)
        edit = EditFile(self.policy, say, off_limits=self._own_files)
        tests = RunTests(self.policy)
        more: tuple[Tool, ...] = (
            Remember(self.notes, say),
            Forget(self.notes, say),
            SwitchProject(self.projects, self.notes, say),
            CreateFile(self.policy, pc, say, off_limits=self._own_files),
            edit,
            tests,
            EditAndTest(edit, tests),
            OpenLink(pc.open_url),
            OpenApp(pc, self.menu, say),
            CloseApp(pc, say),
            PcStatus(pc, self.timers, self.projects),
            Sound(pc, say),
            SetTimer(self.timers, say),
            CancelTimer(self.timers, say),
        )
        for tool in more:
            registry.register(tool)
        if self._links is not None:
            registry.register(self._links)
        return registry

    async def aclose(self) -> None:
        if self._links is not None:
            await self._links.aclose()

    def _switched(self, folder: Path) -> None:
        self.policy.project_root = folder
        self.notes.open(folder)

    def _ring(self, timer: Timer) -> None:
        self._announce(f"{timer.due:%H:%M}: {timer.label}")
        self._pc.ring("AURA timer", timer.label)
