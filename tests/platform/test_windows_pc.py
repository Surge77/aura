"""The real Windows, only looked at: nothing here opens, closes or changes anything."""

from __future__ import annotations

import ctypes
import io
import wave

import pytest

from aura.pc import Folder, PcError, Volume
from aura.platform import screen, top_windows
from aura.platform.alarm import chime
from aura.platform.front_watch import EVENT_SYSTEM_FOREGROUND, front_changes
from aura.platform.windows_pc import WindowsPc


@pytest.fixture
def pc() -> WindowsPc:
    return WindowsPc()


def test_lists_the_start_menu(pc: WindowsPc) -> None:
    apps = pc.installed_apps()
    assert apps
    assert all(app.name and app.app_id for app in apps)


def test_lists_windows_by_the_app_they_belong_to(pc: WindowsPc) -> None:
    windows = pc.open_windows()  # none on a machine nobody is logged in to
    assert all(w.handle and w.app and w.program for w in windows)
    assert not any(w.app == "Windows Explorer" for w in windows)


def test_reads_volume_battery_and_folders(pc: WindowsPc) -> None:
    battery = pc.battery()
    assert battery is None or 0 <= battery.percent <= 100
    assert all(pc.folder(folder).is_absolute() for folder in Folder)
    try:
        volume = pc.volume()
    except PcError:
        pytest.skip("no speaker")
    assert isinstance(volume, Volume)
    assert 0 <= volume.percent <= 100


def test_the_chime_is_a_sound_file() -> None:
    with wave.open(io.BytesIO(chime())) as file:
        seconds = file.getnframes() / file.getframerate()
    assert 2 < seconds < 5


def test_takes_a_picture_of_the_screen(pc: WindowsPc) -> None:
    """In memory only: it is never written anywhere."""
    try:
        shot = pc.screenshot()
    except PcError as exc:
        pytest.skip(str(exc))
    assert shot.jpeg.startswith(b"\xff\xd8")
    assert shot.jpeg.endswith(b"\xff\xd9")
    assert 0 < max(shot.width, shot.height) <= 1920
    table = shot.jpeg.index(b"\xff\xdb") + 5
    assert shot.jpeg[table] == 5  # what quality 85 gives; 8 is the default, 75
    assert "jpeg" not in repr(shot)


class _Titles:
    """Windows, with a title that changes after its length was asked for."""

    def __init__(self, *titles: str) -> None:
        self._titles = list(titles)

    def GetWindowTextLengthW(self, _: int) -> int:  # noqa: N802
        return len(self._titles[0])

    def GetWindowTextW(self, _: int, text: ctypes.Array[ctypes.c_wchar], size: int) -> int:  # noqa: N802
        if len(self._titles) > 1:
            self._titles.pop(0)
        text.value = self._titles[0][: size - 1]
        return len(text.value)


def test_a_title_is_read_whole_or_not_at_all(monkeypatch: pytest.MonkeyPatch) -> None:
    for titles, expected in (
        (("a", ".env - Notepad"), ".env - Notepad"),
        (("a" * 400 + " server.key",), "a" * 400 + " server.key"),
        (("",), ""),
        (("a", "bbbb", "c" * 9, "d" * 16, "e" * 25, "f" * 36, "g" * 49), None),
    ):
        monkeypatch.setattr(top_windows, "_user32", _Titles(*titles))
        assert top_windows._whole_title(1) == expected  # pyright: ignore[reportPrivateUsage]


def test_hears_of_a_window_that_only_flashed_to_the_front() -> None:
    """Announced the way Windows does it, without really moving a window."""
    user32 = ctypes.WinDLL("user32")
    user32.GetDesktopWindow.restype = ctypes.c_void_p
    window = user32.GetDesktopWindow()
    with front_changes() as changes:
        assert window not in changes()
        user32.NotifyWinEvent(EVENT_SYSTEM_FOREGROUND, ctypes.c_void_p(window), 0, 0)
        assert window in changes()


def test_a_picture_belongs_to_the_window_in_front_all_the_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    title_during = screen._title_during  # pyright: ignore[reportPrivateUsage]
    before = top_windows.Front(1, "Editor", "a.py")
    for after, came_to_front, expected in (
        (before, [], "a.py"),
        (before, [1], "a.py"),
        (top_windows.Front(1, "Editor", ".env"), [], "a.py - .env"),
        (before, [2, 1], None),  # came and went during the copy
        (top_windows.Front(2, "Notes", "b"), [], None),
        (None, [], None),
    ):
        monkeypatch.setattr(top_windows, "in_front", lambda after=after: after)
        if expected is None:
            with pytest.raises(PcError, match="Another window"):
                title_during(before, lambda seen=came_to_front: seen)
        else:
            assert title_during(before, lambda seen=came_to_front: seen) == expected
