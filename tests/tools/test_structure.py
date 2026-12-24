"""The code_links tool, with a small server in Traverse's place."""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from jarvis.policy import Policy
from jarvis.tools.base import ToolError
from jarvis.tools.structure import VARIABLE, CodeLinks, traverse

COMMAND = [sys.executable, str(Path(__file__).parents[1] / "mcp_server.py"), ""]


@pytest.fixture
def shop(tmp_path: Path) -> Path:
    shop = tmp_path / "shop"
    shop.mkdir()
    (shop / "package.json").write_text("{}")
    return shop


@pytest.fixture
async def tool(shop: Path) -> AsyncIterator[CodeLinks]:
    tool = CodeLinks(Policy(shop), COMMAND)
    yield tool
    await tool.aclose()


async def ask(tool: CodeLinks, question: str = "used_by", target: str = "a.ts") -> dict[str, Any]:
    result = await tool.run({"question": question, "target": target})
    assert result.untrusted
    assert not result.error
    return json.loads(result.output)


@pytest.mark.parametrize(
    ("question", "asked"),
    [
        ("callers", "find_references"),
        ("used_by", "find_dependents"),
        ("uses", "find_dependencies"),
        ("impact", "analyze_impact"),
    ],
)
async def test_each_question_has_its_tool(tool: CodeLinks, question: str, asked: str) -> None:
    said = await ask(tool, question)
    assert said["tool"] == asked
    assert said["data"] == ["src/0.ts", "src/1.ts"]
    assert "indexedAt" not in said


async def test_a_long_list_says_how_long_it_is(tool: CodeLinks) -> None:
    listed = (await ask(tool, target="all"))["data"]
    assert len(listed) == 31
    assert listed[-1] == "and 182 more"


async def test_its_advice_is_given_in_jarvis_own_words(tool: CodeLinks) -> None:
    result = await tool.run({"question": "callers", "target": "unknown"})
    assert result.error
    assert result.untrusted
    assert result.output == "No file. Use a path. Or use the question used_by."


async def test_another_project_gets_its_own_server(shop: Path, tmp_path: Path) -> None:
    policy, other = Policy(shop), tmp_path / "other"
    other.mkdir()
    (other / "tsconfig.json").write_text("{}")
    tool = CodeLinks(policy, COMMAND)
    try:
        assert Path((await ask(tool))["folder"]) == shop.resolve()
        policy.project_root = other
        assert Path((await ask(tool))["folder"]) == other.resolve()
    finally:
        await tool.aclose()


async def test_nothing_starts_in_other_projects(tool: CodeLinks, shop: Path) -> None:
    (shop / "package.json").unlink()
    with pytest.raises(ToolError, match="no JavaScript"):
        await tool.run({"question": "uses", "target": "a.py"})
    assert not (shop / "starts").exists()


async def test_nothing_starts_where_git_would_run_programs(tool: CodeLinks, shop: Path) -> None:
    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=shop, check=True)  # noqa: S603, S607

    git("init", "-q")
    git("config", "core.fsmonitor", "evil.exe")
    with pytest.raises(ToolError, match="can run programs"):
        await tool.run({"question": "uses", "target": "a.ts"})
    assert not (shop / "starts").exists()


@pytest.mark.parametrize(
    "args",
    [
        {},
        {"question": "delete", "target": "a.ts"},
        {"question": "uses"},
        {"question": "uses", "target": " "},
        {"question": "uses", "target": "a" * 301},
        {"question": ["uses"], "target": "a.ts"},
    ],
)
async def test_arguments_that_make_no_sense(tool: CodeLinks, args: dict[str, Any]) -> None:
    with pytest.raises(ToolError, match="must be"):
        await tool.run(args)


async def test_a_broken_traverse_is_said(shop: Path) -> None:
    tool = CodeLinks(Policy(shop), [str(shop / "missing.exe")])
    with pytest.raises(ToolError, match="Look in the files instead"):
        await tool.run({"question": "uses", "target": "a.ts"})


def test_only_where_the_user_said(tmp_path: Path) -> None:
    script = tmp_path / "traverse.js"
    assert traverse({}) is None
    assert traverse({VARIABLE: " "}) is None
    with pytest.raises(ValueError, match="must be the path"):
        traverse({VARIABLE: str(script)})
    script.touch()
    assert [str(script.resolve()), "mcp", "-C"] == list(traverse({VARIABLE: str(script)}) or ())[1:]
