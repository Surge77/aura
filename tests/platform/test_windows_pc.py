"""The real Windows, only looked at: nothing here opens, closes or changes anything."""

from __future__ import annotations

import contextlib
import ctypes
import io
import wave
from ctypes import wintypes

import pytest

from jarvis.pc import Folder, PcError, Volume
from jarvis.platform import screen, top_windows
from jarvis.platform.alarm import chime
from jarvis.platform.front_watch import (
    EVENT_OBJECT_NAMECHANGE,
    EVENT_SYSTEM_FOREGROUND,
    front_changes,
)
from jarvis.platform.sound import default_devices
from jarvis.platform.windows_pc import WindowsPc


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


def test_hears_what_happens_to_the_window_in_front() -> None:
    """Announced the way Windows does it, without really moving or renaming a window."""
    user32 = ctypes.WinDLL("user32")
    user32.GetDesktopWindow.restype = ctypes.c_void_p
    window = user32.GetDesktopWindow()
    with front_changes() as changes:
        assert window not in changes().came_to_front | changes().renamed
        user32.NotifyWinEvent(EVENT_SYSTEM_FOREGROUND, ctypes.c_void_p(window), 0, 0)
        assert window in changes().came_to_front
        user32.NotifyWinEvent(EVENT_OBJECT_NAMECHANGE, ctypes.c_void_p(window), -4, 0)
        assert window not in changes().renamed  # something inside it
        user32.NotifyWinEvent(EVENT_OBJECT_NAMECHANGE, ctypes.c_void_p(window), 0, 0)
        assert window in changes().renamed


def test_a_picture_leaves_the_messages_of_the_look_key_alone(pc: WindowsPc) -> None:
    """Another press, or the request to stop, may arrive while the picture is taken."""
    user32, kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    message, wm_app, remove = wintypes.MSG(), 0x8000, 1
    user32.PeekMessageW(ctypes.byref(message), None, wm_app, wm_app, 0)  # makes the queue
    assert user32.PostThreadMessageW(kernel32.GetCurrentThreadId(), wm_app, 7, 0)
    with contextlib.suppress(PcError):
        pc.screenshot()
    assert user32.PeekMessageW(ctypes.byref(message), None, wm_app, wm_app, remove)
    assert message.wParam == 7


def test_a_picture_is_of_the_window_the_key_was_pressed_in() -> None:
    with pytest.raises(PcError, match=r"No window|Another window"):
        screen._screenshot(-1)  # pyright: ignore[reportPrivateUsage]


def test_windows_names_its_default_devices() -> None:
    names = default_devices()  # empty on a machine without sound
    assert names == default_devices()
    assert all(name == "" or name.startswith("{") for name in names)
