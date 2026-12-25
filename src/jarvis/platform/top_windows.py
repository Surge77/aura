"""The windows open on the desktop, whose they are, and asking them to close."""

from __future__ import annotations

import ctypes
from collections.abc import Sequence
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path

from jarvis.pc import PcError, Window

_TITLE_TRIES = 5
WM_CLOSE = 0x0010
_GW_OWNER = 4
_GWL_EXSTYLE = -20
_WS_EX_TOOLWINDOW = 0x80
_DWMWA_CLOAKED = 14
_QUERY_LIMITED = 0x1000
_ERROR_ACCESS_DENIED = 5
_MAX_PATH = 32_768

_STORE_FRAME = "ApplicationFrameWindow"  # one Windows program frames every app of this kind
_FRAME_PROGRAM = "ApplicationFrameHost"
_STORE_APP = "Windows.UI.Core.CoreWindow"  # ... and the app itself is a window inside
_FOLDER_WINDOW = "CabinetWClass"  # explorer.exe also owns the desktop and the taskbar

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_dwmapi = ctypes.WinDLL("dwmapi")
_version = ctypes.WinDLL("version")

_EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_user32.EnumWindows.argtypes = (_EnumProc, wintypes.LPARAM)
_user32.IsWindowVisible.argtypes = (wintypes.HWND,)
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.IsWindow.argtypes = (wintypes.HWND,)
_user32.GetWindowTextLengthW.argtypes = (wintypes.HWND,)
_user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
_user32.GetWindow.argtypes = (wintypes.HWND, wintypes.UINT)
_user32.GetWindow.restype = wintypes.HWND
_user32.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
_user32.GetClassNameW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
_user32.FindWindowExW.argtypes = (
    wintypes.HWND,
    wintypes.HWND,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
)
_user32.FindWindowExW.restype = wintypes.HWND
_user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
_user32.PostMessageW.argtypes = (
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
)
_dwmapi.DwmGetWindowAttribute.argtypes = (
    wintypes.HWND,
    wintypes.DWORD,
    ctypes.c_void_p,
    wintypes.DWORD,
)
_kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
_kernel32.OpenProcess.restype = wintypes.HANDLE
_kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
_kernel32.QueryFullProcessImageNameW.argtypes = (
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
)
_version.GetFileVersionInfoSizeW.argtypes = (wintypes.LPCWSTR, ctypes.c_void_p)
_version.GetFileVersionInfoW.argtypes = (
    wintypes.LPCWSTR,
    wintypes.DWORD,
    wintypes.DWORD,
    ctypes.c_void_p,
)
_version.VerQueryValueW.argtypes = (
    ctypes.c_void_p,
    wintypes.LPCWSTR,
    ctypes.POINTER(ctypes.c_void_p),
    ctypes.POINTER(wintypes.UINT),
)


@dataclass(frozen=True)
class Front:
    handle: int
    app: str
    title: str


def front_handle() -> int | None:
    return _user32.GetForegroundWindow()


def in_front() -> Front | None:
    """The window the user is working in, also if it is a dialog or runs as administrator."""
    handle = front_handle()
    if not handle:
        return None
    program, title = _program(handle), _whole_title(handle)
    if title is None:
        raise PcError("The title of the window in front keeps changing.")
    return Front(handle, (_own_name(program) or program.stem) if program else "a program", title)


def open_windows() -> list[Window]:
    """What Alt+Tab shows on this virtual desktop."""
    handles: list[int] = []

    def visit(handle: int, _: int) -> bool:
        if _on_desktop(handle):
            handles.append(handle)
        return True

    _user32.EnumWindows(_EnumProc(visit), 0)
    found: list[Window] = []
    names: dict[Path, str] = {}
    for handle in handles:
        kind, program = _class(handle), _program(handle)
        if program is None:
            continue
        if program.name.casefold() == "explorer.exe":
            if kind == _FOLDER_WINDOW:
                found.append(Window(handle, "File Explorer", program.stem))
            continue
        if kind == _STORE_FRAME and program.stem == _FRAME_PROGRAM:  # the app is still starting
            found.append(Window(handle, _title(handle), _title(handle)))
            continue
        if program not in names:
            names[program] = _own_name(program) or program.stem
        found.append(Window(handle, names[program], program.stem))
    return found


def ask_to_close(windows: Sequence[Window]) -> list[Window]:
    """Returns the windows Windows does not let Jarvis ask."""
    denied: list[Window] = []
    for window in windows:
        if _user32.PostMessageW(window.handle, WM_CLOSE, 0, 0):
            continue
        if ctypes.get_last_error() == _ERROR_ACCESS_DENIED:  # else it is gone already
            denied.append(window)
    return denied


def title(window: Window) -> str:
    return _title(window.handle)


def _on_desktop(handle: int) -> bool:
    if not _user32.IsWindowVisible(handle) or not _user32.GetWindowTextLengthW(handle):
        return False
    if _user32.GetWindow(handle, _GW_OWNER):  # a dialog: it goes with its owner
        return False
    if _user32.GetWindowLongW(handle, _GWL_EXSTYLE) & _WS_EX_TOOLWINDOW:
        return False
    cloaked = wintypes.DWORD()  # there, but not shown: a sleeping Store app, another desktop
    _dwmapi.DwmGetWindowAttribute(handle, _DWMWA_CLOAKED, ctypes.byref(cloaked), 4)
    return not cloaked.value


def _whole_title(handle: int) -> str | None:
    """None if it keeps changing: cut off, it could hide the name of a secret file."""
    for _ in range(_TITLE_TRIES):
        size = _user32.GetWindowTextLengthW(handle) + 2
        text = ctypes.create_unicode_buffer(size)
        if _user32.GetWindowTextW(handle, text, size) < size - 1:  # it did not fill the room
            return text.value
    return None


def _title(handle: int) -> str:
    return _whole_title(handle) or ""


def _class(handle: int) -> str:
    text = ctypes.create_unicode_buffer(256)
    _user32.GetClassNameW(handle, text, 256)
    return text.value


def _program(handle: int) -> Path | None:
    if _class(handle) == _STORE_FRAME:
        handle = _user32.FindWindowExW(handle, None, _STORE_APP, None) or handle
    pid = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
    process = _kernel32.OpenProcess(_QUERY_LIMITED, False, pid.value)
    if not process:
        return None
    try:
        path, size = ctypes.create_unicode_buffer(_MAX_PATH), wintypes.DWORD(_MAX_PATH)
        if not _kernel32.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size)):
            return None
        return Path(path.value)
    finally:
        _kernel32.CloseHandle(process)


def _own_name(program: Path) -> str:
    """The file description in the program's version information: what Task Manager shows."""
    size = _version.GetFileVersionInfoSizeW(str(program), None)
    if not size:
        return ""
    info = ctypes.create_string_buffer(size)
    if not _version.GetFileVersionInfoW(str(program), 0, size, info):
        return ""
    value, length = ctypes.c_void_p(), wintypes.UINT()

    def query(key: str) -> bool:
        found = _version.VerQueryValueW(info, key, ctypes.byref(value), ctypes.byref(length))
        return bool(found and value.value and length.value)

    if not query(r"\VarFileInfo\Translation"):
        return ""
    language, codepage = (wintypes.WORD * 2).from_address(value.value or 0)
    if not query(rf"\StringFileInfo\{language:04x}{codepage:04x}\FileDescription"):
        return ""
    return ctypes.wstring_at(value.value or 0, length.value).split("\0")[0].strip()
