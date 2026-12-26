"""Nothing here asks Windows for administrator rights."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from jarvis import commands, saved
from jarvis.platform import admin, shell, startup


def test_the_task_is_for_this_user_and_paths_stay_text() -> None:
    script = admin.on_script(Path("C:/it's here/pythonw.exe"), "-I -m jarvis", "PC\\me")
    assert "it''s here" in script and "-ne 'PC\\me') { exit 5 }" in script
    assert "-RunLevel Highest" in script and "{" not in script.replace("{ exit 5 }", "")


def test_powershell_can_read_it() -> None:
    script = admin.on_script(Path("C:/it's here/pythonw.exe"), "-I", "PC\\me")
    check = "[void][scriptblock]::Create($env:JARVIS_SCRIPT)"
    done = subprocess.run(  # noqa: S603
        ["powershell", "-NoProfile", "-Command", check],  # noqa: S607
        env={**os.environ, "JARVIS_SCRIPT": script},
        check=False,
    )
    assert done.returncode == 0


def test_startup_as_administrator(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    did = list[str]()
    on = False

    def turned_on(icon: Path, *, at_login: bool = True) -> None:
        did.append(f"startup {at_login}")

    monkeypatch.setattr(startup, "turn_on", turned_on)
    monkeypatch.setattr(startup, "turn_off", lambda: did.append("startup off"))
    monkeypatch.setattr(admin, "turn_on", lambda *_: did.append("admin on"))  # pyright: ignore
    monkeypatch.setattr(admin, "turn_off", lambda: did.append("admin off"))
    monkeypatch.setattr(admin, "is_on", lambda: on)
    file = tmp_path / "settings.toml"
    saved.save(file, {"root": str(tmp_path)})
    assert commands.change_startup(file, on=True, admin=True) == 0
    on = True
    assert commands.change_startup(file, on=True) == 0
    assert commands.change_startup(file, on=False) == 0
    assert did == [
        "startup False",
        "admin on",
        "startup True",
        "admin off",
        "startup off",
        "admin off",
    ]


def test_what_an_administrator_opens_has_the_users_rights(monkeypatch: pytest.MonkeyPatch) -> None:
    ran, opened = list[Any](), list[str]()
    monkeypatch.setattr(subprocess, "Popen", ran.append)
    monkeypatch.setattr(os, "startfile", opened.append)
    for rights in (True, False):
        monkeypatch.setattr(shell, "is_admin", lambda rights=rights: rights)
        shell.open_url("https://example.com/?a=1&b=2")
    assert ran[0][0].endswith("explorer.exe") and ran[0][1] == opened[0]
