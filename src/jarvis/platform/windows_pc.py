"""`jarvis.pc.Pc`, done by Windows."""

from __future__ import annotations

import ctypes
import uuid
from collections.abc import Sequence
from ctypes import wintypes
from pathlib import Path

from jarvis.pc import App, Battery, Folder, MediaKey, PcError, Screenshot, Volume, Window
from jarvis.platform import alarm, power, screen, shell, sound, start_menu, top_windows

_KNOWN_FOLDERS = {  # they move: OneDrive keeps both somewhere else
    Folder.DESKTOP: "B4BFCC3A-DB2C-424C-B029-7FE99A87C641",
    Folder.DOCUMENTS: "FDD39AD0-238F-46AF-ADB4-6C85480369C7",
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
