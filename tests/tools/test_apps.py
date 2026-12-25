from __future__ import annotations

from pathlib import Path

import pytest

from fake_pc import APPS, SHORTCUT, FakePc
from jarvis.pc import App, PcError, Window
from jarvis.tools.apps import CloseApp, OpenApp, StartMenu, is_offered
from jarvis.tools.base import ToolError

CHROME = [Window(1, "Google Chrome", "chrome"), Window(2, "Google Chrome", "chrome")]
NOTEPAD = Window(3, "Notepad", "Notepad")
CHROME_DEV = Window(4, "Google Chrome Dev", "chrome")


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
    menu = StartMenu(pc)
    await menu.ready()
    tool = CloseApp(pc, menu, shown.append)
    assert tool.preview({"name": "chrome"}) == "Close Google Chrome: all its windows (2 now)"
    assert tool.preview({"name": "notepad"}) == "Close Notepad: its window"

    result = await tool.run({"name": "chrome"})

    assert pc.did == ["close [1, 2]"]
    assert result.output == "Google Chrome is closed."
    assert shown == ["Closed Google Chrome"]


async def test_unsaved_work_stays_open_and_is_reported(pc: FakePc) -> None:
    pc.stubborn = True
    result = await CloseApp(pc, StartMenu(pc), print, wait_s=0.01).run({"name": "notepad"})
    assert "still open" in result.output


async def test_closing_what_is_not_open_is_never_put_to_the_user(pc: FakePc) -> None:
    tool = CloseApp(pc, StartMenu(pc), print)
    with pytest.raises(ToolError, match="No window of 'spotify' is open"):
        tool.preview({"name": "spotify"})


async def test_windows_that_run_as_administrator(pc: FakePc) -> None:
    pc.protected = (1,)
    result = await CloseApp(pc, StartMenu(pc), print).run({"name": "chrome"})
    assert "1 of 2 windows of Google Chrome are closed. 1 of its" in result.output
    with pytest.raises(ToolError, match="not closed"):
        await CloseApp(pc, StartMenu(pc), print).run({"name": "chrome"})


async def test_a_repeated_close_does_not_close_the_next_app(pc: FakePc) -> None:
    """The model repeats a call that has worked: seen five times in one evening of real use."""
    pc.windows = [*CHROME, CHROME_DEV, NOTEPAD]
    now = [100.0]
    tool = CloseApp(pc, StartMenu(pc), print, clock=lambda: now[0])
    await tool.run({"name": "Google Chrome"})
    for again in ("Google Chrome", "chrome"):
        with pytest.raises(ToolError, match="Google Chrome is closed already"):
            tool.preview({"name": again})
        with pytest.raises(ToolError, match="Google Chrome is closed already"):
            await tool.run({"name": again})
    assert pc.did == ["close [1, 2]"]

    await tool.run({"name": "Google Chrome Dev"})  # said in full, it is meant
    assert pc.windows == [NOTEPAD]


async def test_an_app_that_was_opened_again_can_be_closed_again(pc: FakePc) -> None:
    tool = CloseApp(pc, StartMenu(pc), print)
    await tool.run({"name": "notepad"})
    pc.windows = [Window(9, "Notepad", "Notepad")]
    await tool.run({"name": "notepad"})
    assert pc.did == ["close [3]", "close [9]"]


async def test_another_app_is_not_closed_because_the_one_meant_is_not_open(pc: FakePc) -> None:
    pc.windows = [CHROME_DEV]
    menu = StartMenu(pc)
    await menu.find("chrome")
    tool = CloseApp(pc, menu, print)
    with pytest.raises(ToolError, match=r"Google Chrome is not open\. Google Chrome Dev is"):
        await tool.run({"name": "chrome"})
    assert pc.did == []
    await tool.run({"name": "chrome dev"})
    assert pc.did == ["close [4]"]


async def test_until_the_apps_are_listed_only_the_exact_name_closes_one(pc: FakePc) -> None:
    pc.windows = [CHROME_DEV]
    menu = StartMenu(pc)
    menu.preload()
    tool = CloseApp(pc, menu, print)
    with pytest.raises(ToolError, match="Ask the user if they mean Google Chrome Dev"):
        tool.preview({"name": "google chrome"})  # it cannot wait
    with pytest.raises(ToolError, match=r"Google Chrome is not open\."):
        await tool.run({"name": "google chrome"})  # it does
    assert pc.did == []


async def test_if_windows_does_not_list_the_apps_nothing_is_guessed(
    pc: FakePc, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fails() -> list[App]:
        raise PcError("no list")

    monkeypatch.setattr(pc, "installed_apps", fails)
    pc.windows = [CHROME_DEV]
    tool = CloseApp(pc, StartMenu(pc), print)
    with pytest.raises(ToolError, match="Ask the user if they mean Google Chrome Dev"):
        await tool.run({"name": "chrome"})
    await tool.run({"name": "Google Chrome Dev"})
    assert pc.did == ["close [4]"]


async def test_the_ten_seconds_begin_when_the_window_is_gone(pc: FakePc) -> None:
    """It may ask about unsaved work first, for as long as the user likes."""
    pc.windows, pc.stubborn = [*CHROME, CHROME_DEV], True
    now = [100.0]
    menu = StartMenu(pc)
    tool = CloseApp(pc, menu, print, wait_s=0.01, clock=lambda: now[0])
    await tool.run({"name": "Google Chrome"})
    now[0] += 60
    await tool.run({"name": "Google Chrome"})  # still open: it may be asked again
    pc.windows, pc.stubborn = [CHROME_DEV], False
    now[0] += 60
    for wait in (0, 9):
        now[0] += wait
        with pytest.raises(ToolError, match="Google Chrome is closed already"):
            await tool.run({"name": "Google Chrome"})
    now[0] += 2
    with pytest.raises(ToolError, match=r"Google Chrome is not open\."):
        await tool.run({"name": "Google Chrome"})


async def test_a_window_may_have_a_longer_name_than_its_app(pc: FakePc) -> None:
    pc.windows = [Window(5, "Microsoft Word", "WINWORD"), Window(6, "Steam Client", "steam")]
    pc.apps = [App("Word", "Word"), App("Steam", "Steam")]
    menu = StartMenu(pc)
    await menu.find("word")
    tool = CloseApp(pc, menu, print)
    await tool.run({"name": "word"})
    await tool.run({"name": "steam"})
    assert pc.did == ["close [5]", "close [6]"]


async def test_two_apps_can_have_the_same_program_file(pc: FakePc) -> None:
    """Chrome and Chrome Dev are both chrome.exe: which one is in front must not decide."""
    pc.windows = [CHROME_DEV, *CHROME]
    menu = StartMenu(pc)
    await menu.ready()
    tool = CloseApp(pc, menu, print)
    assert tool.preview({"name": "chrome"}).startswith("Close Google Chrome: all")
    pc.windows = [Window(7, "Microsoft Word", "WINWORD"), Window(8, "Old Word", "WINWORD")]
    with pytest.raises(ToolError, match="No window of 'winword'"):
        tool.preview({"name": "winword"})
    pc.windows.pop()
    assert tool.preview({"name": "winword"}) == "Close Microsoft Word: its window"
