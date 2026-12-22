"""The real Windows, only looked at: nothing here opens, closes or changes anything."""

from __future__ import annotations

import io
import wave

import pytest

from aura.pc import Folder, PcError, Volume
from aura.platform.alarm import chime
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
