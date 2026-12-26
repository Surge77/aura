from __future__ import annotations

from pathlib import Path

import pytest

from fake_pc import FakePc
from jarvis.pc import Window
from jarvis.tools.base import ToolError
from jarvis.tools.window import MoveWindow

CODE = Window(1, "Visual Studio Code", "Code")
CHROME, SECOND = Window(2, "Google Chrome", "chrome"), Window(3, "Google Chrome", "chrome")


@pytest.fixture
def pc(tmp_path: Path) -> FakePc:
    return FakePc(tmp_path, windows=[CODE, CHROME, SECOND])


@pytest.mark.parametrize(
    ("args", "did", "said"),
    [
        ({"action": "show", "app": "chrome"}, "front 2", "Google Chrome is in front."),
        ({"action": "maximize", "app": "VS Code"}, "maximize 1", "Visual Studio Code is max"),
        ({"action": "minimize"}, "minimize [1]", "Visual Studio Code is min"),  # the one in front
        ({"action": "minimize_all"}, "minimize [1, 2, 3]", "Every window"),
    ],
)
async def test_moves_the_window_that_is_meant(
    pc: FakePc, args: dict[str, str], did: str, said: str
) -> None:
    shown: list[str] = []
    result = await MoveWindow(pc, shown.append).run(args)
    assert pc.did == [did]
    assert result.output.startswith(said)
    assert not result.untrusted
    assert shown == [result.output]


async def test_what_is_not_there_is_not_guessed(pc: FakePc) -> None:
    tool = MoveWindow(pc, print)
    with pytest.raises(ToolError, match="No window of 'spotify' is open"):
        await tool.run({"action": "show", "app": "spotify"})
    with pytest.raises(ToolError, match="'action' must be one of show"):
        await tool.run({"action": "close", "app": "chrome"})
    pc.windows = []
    with pytest.raises(ToolError, match="no app in front"):
        await tool.run({"action": "maximize"})
    assert pc.did == []
