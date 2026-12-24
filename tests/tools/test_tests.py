from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from jarvis.policy import Policy
from jarvis.tools import tests as module
from jarvis.tools.base import ToolError
from jarvis.tools.find_tests import MAX_FILES
from jarvis.tools.tests import RunTests

FAILING = """
import os

def test_good():
    assert True

def test_late():
    assert 11 > 14, os.environ.get("GEMINI_API_KEY", "no key here")
"""


@pytest.fixture
def project(tmp_path: Path) -> Path:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_orders.py").write_text(FAILING)
    return tmp_path


@pytest.fixture
def tool(project: Path, monkeypatch: pytest.MonkeyPatch) -> RunTests:
    def python(_: Path) -> list[str]:
        return [sys.executable]  # it has pytest

    monkeypatch.setattr(module, "_python", python)
    return RunTests(Policy(project))


async def test_runs_exactly_what_was_shown(
    tool: RunTests, project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "leaked")
    args = {"path": "tests/test_orders.py", "name": "late"}
    shown = tool.preview(args)
    assert f"{sys.executable} -m pytest -q --tb=short --color=no -k late " in shown
    assert shown.endswith(rf".\tests\test_orders.py{chr(10)}in {project.resolve()}")

    result = await tool.run(args)
    assert result.untrusted
    assert result.output.startswith("The tests did not pass (exit code 1).")
    assert "1 failed, 1 deselected" in result.output
    assert "no key here" in result.output
    with pytest.raises(ToolError, match="No test has that"):
        await tool.run({"name": "good and late"})  # only pytest can tell
    assert "passed" in (await tool.run({"name": "good"})).output


@pytest.mark.parametrize(
    ("args", "reason"),
    [
        ({"path": "../elsewhere"}, "outside the project"),
        ({"path": "missing.py"}, "not a Python test file"),
        ({"name": "--rootdir=C:/"}, "must be words"),
        ({"name": "x; calc"}, "must be words"),
        ({"name": "late_order"}, "No test has that"),
        ({"name": "late", "path": "other"}, "not a Python test file"),
        ({"runner": "make"}, "pytest or npm"),
        ({"runner": "npm"}, "no test script"),
        ({"path": 3}, "must be text"),
    ],
)
def test_the_model_only_chooses_which_tests(
    tool: RunTests, args: dict[str, object], reason: str
) -> None:
    with pytest.raises(ToolError, match=reason):
        tool.preview(args)


def test_a_name_is_looked_for_before_the_user_is_asked(tool: RunTests, project: Path) -> None:
    assert "-k Late" in tool.preview({"name": "Late"})
    assert '-k "orders and good"' in tool.preview({"name": "orders good"})  # file and test
    with pytest.raises(ToolError, match="No test has that"):
        tool.preview({"name": "nothing like it"})
    for number in range(MAX_FILES):
        (project / "tests" / f"test_{number}.py").touch()
    assert "nothing" in tool.preview({"name": "nothing like it"})  # too many to look through


@pytest.mark.parametrize(
    ("file", "text"),
    [
        ("tests/test_more.py", "@pytest.mark.parametrize('x', [1], ids=['evening'])\ndef test(x):"),
        ("test_evening.py", "def test_top(): ..."),
        ("tests/conftest.py", "def pytest_generate_tests(metafunc): ..."),
        ("shop/basket/evening_test.py", "def test_nested(): ..."),
        ("pytest.ini", "[pytest]\npython_files = check_*.py"),
    ],
)
def test_a_name_that_may_exist_is_not_refused(
    tool: RunTests, project: Path, file: str, text: str
) -> None:
    with pytest.raises(ToolError, match="No test has that"):
        tool.preview({"name": "evening"})
    (project / file).parent.mkdir(parents=True, exist_ok=True)
    (project / file).write_text(text)
    assert "-k evening" in tool.preview({"name": "evening"})


async def test_other_names_for_test_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "_python", lambda _: [sys.executable])  # pyright: ignore
    tool = RunTests(Policy(tmp_path))
    with pytest.raises(ToolError, match="No pytest or npm"):
        tool.preview({})
    assert "-m pytest" in tool.preview({"runner": "pytest"})  # the user may know better
    with pytest.raises(ToolError, match="found no tests"):
        await tool.run({"runner": "pytest"})
    (tmp_path / "orders_test.py").write_text("def test_it(): ...")
    assert "passed" in (await tool.run({})).output


def test_npm_shows_all_its_scripts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "_npm", lambda: ("node", "npm-cli.js", "test"))
    tool, package = RunTests(Policy(tmp_path)), tmp_path / "package.json"
    with pytest.raises(ToolError, match="No pytest or npm"):
        tool.preview({})
    package.write_text(json.dumps({"scripts": {"pretest": "tsc", "test": "vitest run"}}))
    assert "npm-cli.js test\nnpm's pretest is: tsc\nnpm's test is: vitest run\n" in tool.preview({})
    with pytest.raises(ToolError, match="leave out"):
        tool.preview({"runner": "npm", "name": "late"})
    for useless in ('{"scripts": {"test": "echo no test specified"}}', "[]", "{", '{"scripts": 1}'):
        package.write_text(useless)
        with pytest.raises(ToolError, match="No pytest or npm"):
            tool.preview({})


def test_uses_the_projects_own_python(project: Path) -> None:
    python = project / ".venv" / "Scripts" / "python.exe"
    python.parent.mkdir(parents=True)
    python.touch()
    assert str(python) in RunTests(Policy(project)).preview({})


def test_long_output_keeps_both_ends() -> None:
    text = module._shortened("first\n" + "x\n" * 9_000 + "last")  # pyright: ignore[reportPrivateUsage]
    assert text.startswith("first")
    assert text.endswith("last")
    assert len(text) < module.MAX_CHARS + 50
