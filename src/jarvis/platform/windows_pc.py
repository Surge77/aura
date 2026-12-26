"""`jarvis.pc.Pc`, done by Windows."""

from __future__ import annotations

import ctypes
import uuid
from collections.abc import Sequence
from ctypes import wintypes
from pathlib import Path

from jarvis.pc import (
    App,
    Battery,
    Folder,
    MediaKey,
    PcError,
    Screenshot,
    Shortcut,
    Thing,
    Volume,
    Window,
)
from jarvis.platform import (
    alarm,
    arrange,
    elements,
    keyboard,
    mouse,
    power,
    recycle,
    rest,
    screen,
    shell,
    sound,
    start_menu,
    top_windows,
)

_KNOWN_FOLDERS = {  # they move: OneDrive keeps both somewhere else
    Folder.DESKTOP: "B4BFCC3A-DB2C-424C-B029-7FE99A87C641",
    Folder.DOCUMENTS: "FDD39AD0-238F-46AF-ADB4-6C85480369C7",
    Folder.DOWNLOADS: "374DE290-123F-4565-9164-39C4925E467B",
    Folder.PICTURES: "33E28130-4E1E-4676-835A-98395C3BC3BB",
    Folder.MUSIC: "4BD8D571-6D19-48D3-BE97-422220080E43",
    Folder.VIDEOS: "18989B1D-99B5-455B-841C-AB7C74E4DDFC",
}

_shell32 = ctypes.WinDLL("shell32")
_shell32.SHGetKnownFolderPath.argtypes = (
    ctypes.c_char_p,
    wintypes.DWORD,
    wintypes.HANDLE,
    ctypes.POINTER(ctypes.c_void_p),
)
_ole32 = ctypes.WinDLL("ole32")
_ole32.CoTaskMemFree.argtypes = (ctypes.c_void_p,)


class WindowsPc:
    def open_url(self, url: str) -> None:
        shell.open_url(url)

    def installed_apps(self) -> list[App]:
        return start_menu.installed_apps()

    def launch(self, app: App) -> None:
        start_menu.launch(app)

    def open_windows(self) -> list[Window]:
        return top_windows.open_windows()

    def ask_to_close(self, windows: Sequence[Window]) -> list[Window]:
        return top_windows.ask_to_close(windows)

    def front_window(self) -> Window | None:
        front = top_windows.front_handle()
        return next((w for w in top_windows.open_windows() if w.handle == front), None)

    def title_of(self, window: Window) -> str:
        return top_windows.title(window)

    def to_front(self, window: Window) -> None:
        arrange.to_front(window)

    def maximize(self, window: Window) -> None:
        arrange.maximize(window)

    def minimize(self, windows: Sequence[Window]) -> None:
        arrange.minimize(windows)

    def press(self, window: Window, shortcut: Shortcut) -> None:
        _still_in_front(window)
        keyboard.press(shortcut)

    def write(self, window: Window, text: str, *, enter: bool) -> None:
        _still_in_front(window)
        keyboard.write(text, enter=enter)

    def open_path(self, path: Path) -> None:
        shell.open_path(path)

    def things_in_front(self) -> list[Thing]:
        return elements.things_in_front()

    def on_picture(self, x: float, y: float) -> tuple[int, int]:
        return screen.on_picture(x, y)

    def click(self, x: int, y: int, *, button: str = "left", times: int = 1) -> None:
        mouse.click(x, y, button=button, times=times)

    def scroll(self, notches: int, x: int, y: int) -> None:
        mouse.scroll(notches, x, y)

    def press_keys(self, keys: str, times: int = 1) -> None:
        keyboard.press_keys(keys, times)

    def recycle(self, paths: Sequence[Path]) -> None:
        recycle.recycle(paths)

    def lock(self) -> None:
        rest.lock()

    def shut_down(self, *, restart: bool) -> None:
        rest.shut_down(restart=restart)

    def sleep(self) -> None:
        rest.sleep()

    def screenshot(self) -> Screenshot:
        return screen.screenshot()

    def volume(self) -> Volume:
        return sound.volume()

    def set_volume(self, percent: int | None = None, muted: bool | None = None) -> None:
        sound.set_volume(percent, muted)

    def press_media(self, key: MediaKey) -> None:
        sound.press_media(key)

    def battery(self) -> Battery | None:
        return power.battery()

    def folder(self, which: Folder) -> Path:
        path = ctypes.c_void_p()
        folder_id = uuid.UUID(_KNOWN_FOLDERS[which]).bytes_le
        failed = _shell32.SHGetKnownFolderPath(folder_id, 0, None, ctypes.byref(path))
        try:
            if failed or not path.value:
                raise PcError(f"Windows does not say where the {which} folder is.")
            return Path(ctypes.wstring_at(path.value))
        finally:
            _ole32.CoTaskMemFree(path)

    def ring(self, title: str, text: str) -> None:
        alarm.ring(title, text)


def _still_in_front(window: Window) -> None:
    if top_windows.front_handle() != window.handle:
        raise PcError(f"{window.app} is not in front any more.")
