"""What Jarvis's tools work on, and the tools themselves, for `jarvis talk` and the test benches."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from jarvis.browser.errand import Errands
from jarvis.claude_code import ClaudeCode, Job
from jarvis.look import Eye
from jarvis.notes import Notes
from jarvis.pc import Pc
from jarvis.policy import Policy
from jarvis.projects import Projects
from jarvis.redact import redact
from jarvis.timers import Timer, TimerError, Timers, local_now
from jarvis.tools.apps import CloseApp, OpenApp, StartMenu
from jarvis.tools.base import Tool, ToolRegistry
from jarvis.tools.browse import BrowserTask, UseBrowser
from jarvis.tools.claude_code import AskClaudeCode, ClaudeCodeStatus
from jarvis.tools.command import RunCommand
from jarvis.tools.create import CreateFile
from jarvis.tools.delete import DeleteFiles
from jarvis.tools.edit import EditFile
from jarvis.tools.edit_and_test import EditAndTest
from jarvis.tools.fs import ListDir, ReadFile
from jarvis.tools.git import GitStatus
from jarvis.tools.hands import Click, PressKeys, Scroll
from jarvis.tools.look import LookAtScreen
from jarvis.tools.notes import Forget, Remember
from jarvis.tools.open_file import OpenFile
from jarvis.tools.pc import PcStatus, Sound
from jarvis.tools.project import SwitchProject
from jarvis.tools.rest import Rest
from jarvis.tools.search import SearchProject
from jarvis.tools.search_web import SearchWeb
from jarvis.tools.structure import CodeLinks
from jarvis.tools.tab import Tab
from jarvis.tools.tests import RunTests
from jarvis.tools.timer import CancelTimer, SetTimer
from jarvis.tools.type_text import TypeText
from jarvis.tools.weather import Weather
from jarvis.tools.web import OpenLink
from jarvis.tools.window import MoveWindow


def read_only_tools(policy: Policy) -> ToolRegistry:
    registry = ToolRegistry()
    for tool in (ListDir(policy), ReadFile(policy), SearchProject(policy), GitStatus(policy)):
        registry.register(tool)
    return registry


class Desk:
    """One user's project, notes, timers and PC. `announce` shows them what Jarvis did."""

    def __init__(
        self,
        root: Path,
        pc: Pc,
        announce: Callable[[str], None],
        *,
        notes: Path,
        projects: Path,
        settings: Path | None = None,  # what Jarvis starts with, which no tool may change
        timers: Path | None = None,  # where they are kept; without it, they end with Jarvis
        traverse: Sequence[str] | None = None,
        full_access: bool = False,  # nothing waits for the user's key (ADR-0038)
        unlimited: bool = False,  # and nothing on the PC is out of reach (ADR-0049)
        eye: Eye | None = None,  # without it, only the look key shows the screen
        search_key: str | None = None,  # Tavily's: more searches than without
        claude: Sequence[str] | None = None,  # the command that starts Claude Code
        errands: Errands | None = None,  # tasks in the user's browser (ADR-0052)
    ) -> None:
        self._pc = pc
        self._eye = eye
        self._search_key = search_key
        self._full_access = full_access
        self._announce = announce
        self._own_files = (notes, projects, *(file for file in (settings, timers) if file))
        self.policy = Policy(root, unlimited=unlimited)
        self.notes = Notes(notes, root)
        self.projects = Projects(projects, root, self._switched)
        self.timers = Timers(self._ring, path=timers)
        self.menu = StartMenu(pc)
        self._errands = errands if unlimited else None
        self._links = CodeLinks(self.policy, traverse) if traverse else None
        done = self._claude_is_done
        self._claude = ClaudeCode(claude, done, unlimited=unlimited) if claude else None
        self._commands = RunCommand(self.policy, self._tell_and_ring) if unlimited else None

    def tools(self) -> ToolRegistry:
        pc, say = self._pc, self._announce
        registry = read_only_tools(self.policy)
        edit = EditFile(self.policy, say, off_limits=self._own_files)
        tests = RunTests(self.policy)
        opens = OpenApp(pc, self.menu, say, any_app=self._full_access)
        more: tuple[Tool, ...] = (
            Remember(self.notes, say),
            Forget(self.notes, say),
            SwitchProject(self.projects, self.notes, say),
            CreateFile(self.policy, pc, say, off_limits=self._own_files),
            edit,
            tests,
            EditAndTest(edit, tests),
            OpenLink(pc.open_url),
            opens,
            CloseApp(pc, self.menu, say),
            MoveWindow(pc, say),
            Tab(pc, say),
            TypeText(pc, say, opens.in_front_before),
            OpenFile(self.policy, pc, say),
            Rest(pc, say, off=self.policy.unlimited),
            PcStatus(pc, self.timers, self.projects),
            Sound(pc, say),
            SetTimer(self.timers, say),
            CancelTimer(self.timers, say),
            SearchWeb(say, self._search_key),
            Weather(say),
        )
        for tool in more:
            registry.register(tool)
        if self._commands is not None:
            registry.register(self._commands)
            delete = DeleteFiles(self.policy, pc, say, off_limits=self._own_files)
            for tool in (delete, Click(pc, say), PressKeys(pc, say), Scroll(pc)):
                registry.register(tool)
        if self._errands is not None:
            registry.register(UseBrowser(self._errands, say, self._tell_and_ring))
            registry.register(BrowserTask(self._errands))
        if self._eye is not None:
            registry.register(LookAtScreen(self._eye))
        if self._links is not None:
            registry.register(self._links)
        if self._claude is not None:
            registry.register(AskClaudeCode(self.policy, self._claude, say))
            registry.register(ClaudeCodeStatus(self._claude, say))
        return registry

    def restore_timers(self) -> None:
        """Those of the last time, and one ring for all that came due while Jarvis was off."""
        try:
            missed = self.timers.restore()
        except TimerError as exc:
            self._announce(str(exc))
            return
        if missed:
            now = local_now()
            listed = "; ".join(f"{timer.label} ({timer.when(now)})" for timer in missed)
            self._announce(f"Due while Jarvis was off: {listed}")
            self._pc.ring("While Jarvis was off", listed)

    async def aclose(self) -> None:
        if self._claude is not None and (job := await self._claude.stop()) is not None:
            self._announce(f"Claude Code had not finished, and was stopped: {job.task}")
        if self._errands is not None:
            await self._errands.aclose()
        if self._commands is not None:
            for command in await self._commands.aclose():
                self._announce(f"This had not finished, and was stopped: {command}")
        if self._links is not None:
            await self._links.aclose()

    def _switched(self, folder: Path) -> None:
        self.policy.project_root = folder
        self.notes.open(folder)

    def _claude_is_done(self, job: Job) -> None:
        title = "Claude Code did not finish" if job.failed else "Claude Code is done"
        said = redact(job.said).text.replace("`", "").replace("**", "")
        self._tell_and_ring(title, said)

    def _tell_and_ring(self, title: str, text: str) -> None:
        self._announce(f"{title}: {text}")
        self._pc.ring(title, text[:200])

    def _ring(self, timer: Timer) -> None:
        self._announce(f"{timer.due:%H:%M}: {timer.label}")
        self._pc.ring("Jarvis timer", timer.label)
