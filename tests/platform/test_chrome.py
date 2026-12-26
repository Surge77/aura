"""Finding Chrome, and the user's own variables."""

from __future__ import annotations

import uuid
import winreg
from pathlib import Path

import pytest

from jarvis.pc import PcError, Window
from jarvis.platform import chrome, top_windows


def test_a_variable_is_saved_for_the_user() -> None:
    key = f"Software\\jarvis-test-{uuid.uuid4()}"
    try:
        chrome.save_variable("NAME", "value", key=key)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as opened:
            assert winreg.QueryValueEx(opened, "NAME") == ("value", winreg.REG_SZ)
        assert chrome.saved_variable("NAME", key=key) == "value"
        assert chrome.saved_variable("OTHER", key=key) is None
    finally:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)


def test_the_extension_is_looked_for_in_the_first_profile(tmp_path: Path) -> None:
    environ = {"LOCALAPPDATA": str(tmp_path)}
    assert not chrome.has_extension(environ)
    data = tmp_path / "Google" / "Chrome" / "User Data"
    (data / "Default" / "Extensions" / chrome.EXTENSION).mkdir(parents=True)
    assert chrome.has_extension(environ)


def test_chrome_is_only_opened_if_it_is_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    windows: list[Window] = []
    started: list[str] = []

    def start(what: str) -> None:
        started.append(what)
        windows.append(Window(1, "Google Chrome", "chrome"))

    monkeypatch.setattr(chrome, "program", lambda: Path("chrome.exe"))
    monkeypatch.setattr(chrome, "start", start)
    monkeypatch.setattr(top_windows, "open_windows", lambda: windows)
    chrome.open_if_closed()
    chrome.open_if_closed()
    assert started == ["chrome.exe"]

    windows.clear()
    monkeypatch.setattr(chrome, "start", started.append)
    with pytest.raises(PcError, match="does not open"):
        chrome.open_if_closed(within_s=0)
