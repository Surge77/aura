from __future__ import annotations

from pathlib import Path

import pytest

from fake_pc import APPS, SHORTCUT, FakePc
from jarvis.pc import App, PcError, Window
from jarvis.tools.apps import CloseApp, OpenApp, StartMenu, is_offered
from jarvis.tools.base import ToolError

CHROME = [Window(1, "Google Chrome", "chrome"), Window(2, "Google Chrome", "chrome")]
NOTEPAD = Window(3, "Notepad", "Notepad")


@pytest.fixture
def pc(tmp_path: Path) -> FakePc:
    return FakePc(tmp_path, windows=[*CHROME, NOTEPAD])


def test_only_programs_are_offered() -> None:
    left_out = {app.name for app in APPS if not is_offered(app)}
    assert left_out == {"Release Notes", "Speccy Homepage", "Uninstall", "ShareX cleanup"}
    assert not is_offered(App("Uninstall Zoom Workplace", SHORTCUT))
    assert is_offered(App("Services", r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\services.msc"))
    assert not is_offered(App("Examples", r"C:\Program Files\Inno Setup 6\Examples"))


async def test_opens_what_windows_listed_and_says_so(pc: FakePc) -> None:
    shown: list[str] = []
    tool = OpenApp(pc, StartMenu(pc), shown.append)

    result = await tool.run({"name": "chrome"})

    assert pc.did == ["launch Chrome"]
    assert shown == ["Opened Google Chrome"]
    assert not result.untrusted  # or opening two apps would need the key


async def test_an_unclear_name_opens_nothing_and_gives_the_choices(pc: FakePc) -> None:
    tool = OpenApp(pc, StartMenu(pc), print)
    with pytest.raises(ToolError, match="Visual Studio Code; Visual Studio Installer"):
        await tool.run({"name": "visual studio"})
    with pytest.raises(ToolError, match=r"no installed app called 'uninstall'\.$"):
        await tool.run({"name": "uninstall"})
    with pytest.raises(ToolError, match="'name' must"):
        await tool.run({"name": 5})
    assert pc.did == []


async def test_a_shortcut_with_arguments_needs_the_key(pc: FakePc) -> None:
    menu = StartMenu(pc)
    tool = OpenApp(pc, menu, print)
    # Before the list is there nobody could know: then it is found out, and not opened.
    assert not tool.needs_key({"name": "git bash"})
    with pytest.raises(ToolError, match="needs the user's key"):
        await tool.run({"name": "git bash"})
    assert pc.did == []

    assert tool.needs_key({"name": "git bash"})
    assert not tool.needs_key({"name": "calculator"})
    assert tool.preview({"name": "git bash"}).startswith("Open Git Bash\nIt is a shortcut")
    await tool.run({"name": "git bash"})
    assert pc.did == [f"launch {SHORTCUT}"]


async def test_the_list_is_read_ahead_and_again_when_a_name_is_new(pc: FakePc) -> None:
    menu = StartMenu(pc)
    menu.preload()
    assert (await menu.find("calculator")).item == APPS[0]
    assert pc.listed == 1

    pc.apps.append(App("Spotify", "Spotify"))
    assert (await menu.find("spotify")).item == App("Spotify", "Spotify")
    assert pc.listed == 2


async def test_no_list_is_not_the_same_as_no_app(pc: FakePc) -> None:
    pc.error = PcError("no")
    menu = StartMenu(pc)
    menu.preload()
    with pytest.raises(ToolError, match="did not list"):
        await menu.find("calculator")
    pc.error = None
    assert (await menu.find("calculator")).item == APPS[0]


async def test_closes_every_window_of_one_app(pc: FakePc) -> None:
    shown: list[str] = []
    tool = CloseApp(pc, shown.append)
    assert tool.preview({"name": "chrome"}) == "Close Google Chrome: all its windows (2 now)"
    assert tool.preview({"name": "notepad"}) == "Close Notepad: its window"

    result = await tool.run({"name": "chrome"})

    assert pc.did == ["close [1, 2]"]
    assert result.output == "Google Chrome is closed."
    assert shown == ["Closed Google Chrome"]


async def test_unsaved_work_stays_open_and_is_reported(pc: FakePc) -> None:
    pc.stubborn = True
    result = await CloseApp(pc, print, wait_s=0.01).run({"name": "notepad"})
    assert "still open" in result.output


async def test_closing_what_is_not_open_is_never_put_to_the_user(pc: FakePc) -> None:
    tool = CloseApp(pc, print)
    with pytest.raises(ToolError, match="No window of 'spotify' is open"):
        tool.preview({"name": "spotify"})


async def test_windows_that_run_as_administrator(pc: FakePc) -> None:
    pc.protected = (1,)
    result = await CloseApp(pc, print).run({"name": "chrome"})
    assert "1 of 2 windows of Google Chrome are closed. 1 of its" in result.output
    with pytest.raises(ToolError, match="not closed"):
        await CloseApp(pc, print).run({"name": "chrome"})
