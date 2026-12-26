"""The server that works the browser, its setup, and the token that opens the user's Chrome."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from jarvis.browser import setup
from jarvis.browser.chrome import CLI, TOKEN, BrowserError, Chrome
from jarvis.mcp import McpServer
from jarvis.pc import PcError
from jarvis.platform import chrome as chrome_app

SERVER = Path(__file__).parents[1] / "mcp_server.py"
SECRET = "abcdefghijklmnopqrstuvwxyz-0123456789"  # noqa: S105


def chrome(folder: Path, opened: list[str]) -> Chrome:
    made = Chrome(folder, SECRET, lambda: opened.append("Chrome"))
    server = McpServer([sys.executable, str(SERVER), ""], folder, env={"GEMINI_API_KEY": SECRET})
    made._server = server  # pyright: ignore[reportPrivateUsage]
    return made


async def test_chrome_is_opened_once_before_the_server_needs_it(tmp_path: Path) -> None:
    opened: list[str] = []
    browser = chrome(tmp_path, opened)
    answer = json.loads(await browser.act("browser_click", {"target": "e1"}))
    assert (answer["tool"], answer["target"]) == ("browser_click", "e1")
    assert answer["key"] == SECRET  # this server is told its own secret
    await browser.act("browser_snapshot", {})
    assert opened == ["Chrome"]
    with pytest.raises(BrowserError, match="No file"):
        await browser.act("browser_click", {"target": "unknown"})
    await browser.close()


async def test_without_chrome_it_says_so(tmp_path: Path) -> None:
    def fails() -> None:
        raise PcError("Chrome is not installed.")

    with pytest.raises(BrowserError, match="not installed"):
        await Chrome(tmp_path, SECRET, fails).act("browser_snapshot", {})


def test_the_token_is_not_on_the_command_line(tmp_path: Path) -> None:
    server = Chrome(tmp_path, SECRET, lambda: None)._server  # pyright: ignore[reportPrivateUsage]
    assert SECRET not in str(server._command)  # pyright: ignore[reportPrivateUsage]


@pytest.mark.parametrize("text", [SECRET, f"{TOKEN}={SECRET}\n", f' "{SECRET}" '])
def test_the_token_as_it_is_copied(text: str) -> None:
    assert setup.token_in(text) == SECRET


@pytest.mark.parametrize("text", ["", "hello", "two words that are long enough", "a" * 300])
def test_what_is_not_a_token(text: str) -> None:
    with pytest.raises(setup.SetupError):
        setup.token_in(text)


def test_it_is_only_there_with_server_and_token(tmp_path: Path, monkeypatch: Any) -> None:
    saved: dict[str, str] = {}
    monkeypatch.setattr(chrome_app, "saved_variable", saved.get)
    monkeypatch.setattr(setup.shutil, "which", lambda _: "node")  # pyright: ignore
    assert setup.ready(tmp_path, {TOKEN: SECRET}) is None
    (tmp_path / CLI).parent.mkdir(parents=True)
    (tmp_path / CLI).touch()
    assert setup.ready(tmp_path, {}) is None
    assert setup.ready(tmp_path, {TOKEN: SECRET}) == SECRET
    saved[TOKEN] = SECRET  # after this program's window was opened
    assert setup.ready(tmp_path, {}) == SECRET


@pytest.fixture
def pages(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    shown: list[str] = []
    monkeypatch.setattr(chrome_app, "show", shown.append)
    monkeypatch.setattr(chrome_app, "has_extension", lambda: len(shown) > 0)
    monkeypatch.setattr(setup, "install", lambda _: shown.append("installed"))  # pyright: ignore
    return shown


def test_setting_it_up(
    tmp_path: Path,
    pages: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    saved: dict[str, str] = {}
    monkeypatch.setattr(chrome_app, "save_variable", saved.__setitem__)
    monkeypatch.setattr(chrome_app, "has_extension", lambda: setup.STORE in pages)
    answers = iter(["", SECRET])
    assert setup.set_up(tmp_path, lambda _: next(answers)) == 0
    assert pages == ["installed", setup.STORE, setup.STATUS]
    assert saved == {TOKEN: SECRET}
    assert SECRET not in capsys.readouterr().out


def test_a_wrong_token_is_not_saved(
    tmp_path: Path, pages: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(chrome_app, "save_variable", pytest.fail)
    assert setup.set_up(tmp_path, lambda _: "oops") == 1


def test_the_packages_are_pinned_with_their_hashes() -> None:
    folder = Path(setup.__file__).parent
    wanted = json.loads((folder / "package.json").read_text("utf-8"))["dependencies"]
    locked = json.loads((folder / "package-lock.json").read_text("utf-8"))["packages"]
    assert locked[""]["dependencies"] == wanted
    for name, package in locked.items():
        if name:
            assert package["integrity"].startswith("sha512-"), name
            assert package["resolved"].startswith("https://registry.npmjs.org/"), name
