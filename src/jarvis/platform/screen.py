"""One picture of the monitor the user is working on, straight from Windows.

GDI copies the pixels and GDI+ writes the JPEG, in memory only. An image library would do no more,
and the usual one had an open security advisory without a fixed release (ADR-0029).
"""

from __future__ import annotations

import ctypes
import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from ctypes import wintypes

from jarvis.pc import PcError, Screenshot
from jarvis.platform import top_windows
from jarvis.platform.front_watch import Changes, front_changes

MAX_SIDE = 1920
_QUALITY = 85
_TRIES = 5
_MOVED = "Another window came to the front just then. Press the key again."
_PER_MONITOR_AWARE_V2 = -4
_NEAREST = 2
_HALFTONE = 4
_SRCCOPY_LAYERED = 0x00CC0020 | 0x40000000  # with translucent windows
_JPEG = uuid.UUID("557CF401-1A04-11D3-9A73-0000F81EF32E").bytes_le
_QUALITY_SETTING = uuid.UUID("1D5BE4B5-FA4A-452D-9CDD-5DB35105E7EB").bytes_le
_LONG = 4
_FROM_HERE = 1

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_gdi32 = ctypes.WinDLL("gdi32")
_gdiplus = ctypes.WinDLL("gdiplus")
_ole32 = ctypes.WinDLL("ole32")
_kernel32 = ctypes.WinDLL("kernel32")


class _MonitorInfo(ctypes.Structure):
    _fields_ = (
        ("size", wintypes.DWORD),
        ("bounds", wintypes.RECT),
        ("work", wintypes.RECT),
        ("flags", wintypes.DWORD),
    )


class _Startup(ctypes.Structure):
    _fields_ = (
        ("version", ctypes.c_uint32),
        ("callback", ctypes.c_void_p),
        ("no_thread", wintypes.BOOL),
        ("no_codecs", wintypes.BOOL),
    )


class _Parameter(ctypes.Structure):
    _fields_ = (
        ("setting", ctypes.c_char * 16),
        ("values", wintypes.ULONG),
        ("type", wintypes.ULONG),
        ("value", ctypes.c_void_p),
    )


class _Parameters(ctypes.Structure):
    _fields_ = (("count", wintypes.UINT), ("first", _Parameter))  # nested: it is aligned to 8


_ptr, _int, _out = ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)
_user32.SetThreadDpiAwarenessContext.argtypes = (_ptr,)
_user32.SetThreadDpiAwarenessContext.restype = _ptr
_user32.MonitorFromWindow.argtypes = (_ptr, wintypes.DWORD)
_user32.MonitorFromWindow.restype = _ptr
_user32.GetMonitorInfoW.argtypes = (_ptr, ctypes.POINTER(_MonitorInfo))
_user32.GetDC.argtypes = (_ptr,)
_user32.GetDC.restype = _ptr
_user32.ReleaseDC.argtypes = (_ptr, _ptr)
_gdi32.CreateCompatibleDC.argtypes = (_ptr,)
_gdi32.CreateCompatibleDC.restype = _ptr
_gdi32.CreateCompatibleBitmap.argtypes = (_ptr, _int, _int)
_gdi32.CreateCompatibleBitmap.restype = _ptr
_gdi32.SelectObject.argtypes = (_ptr, _ptr)
_gdi32.SelectObject.restype = _ptr
_gdi32.SetStretchBltMode.argtypes = (_ptr, _int)
_gdi32.SetBrushOrgEx.argtypes = (_ptr, _int, _int, _ptr)
_gdi32.StretchBlt.argtypes = (_ptr, *(_int,) * 4, _ptr, *(_int,) * 4, wintypes.DWORD)
_gdi32.DeleteDC.argtypes = (_ptr,)
_gdi32.DeleteObject.argtypes = (_ptr,)
_gdiplus.GdiplusStartup.argtypes = (_out, ctypes.POINTER(_Startup), _ptr)
_gdiplus.GdiplusShutdown.argtypes = (_ptr,)
_gdiplus.GdiplusShutdown.restype = None
_gdiplus.GdipCreateBitmapFromHBITMAP.argtypes = (_ptr, _ptr, _out)
_gdiplus.GdipSaveImageToStream.argtypes = (_ptr, _ptr, ctypes.c_char_p, _ptr)
_gdiplus.GdipDisposeImage.argtypes = (_ptr,)
_ole32.CreateStreamOnHGlobal.argtypes = (_ptr, wintypes.BOOL, _out)
_ole32.GetHGlobalFromStream.argtypes = (_ptr, _out)
_kernel32.GlobalLock.argtypes = (_ptr,)
_kernel32.GlobalLock.restype = _ptr
_kernel32.GlobalUnlock.argtypes = (_ptr,)
_release = ctypes.WINFUNCTYPE(ctypes.c_ulong)(2, "Release")
_seek = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.c_longlong, wintypes.DWORD, ctypes.POINTER(ctypes.c_ulonglong)
)(5, "Seek")


def screenshot() -> Screenshot:
    """The whole monitor that holds most of the window in front."""
    meant = top_windows.front_handle()  # now, not when the thread has started
    # A thread of its own (see front_watch): that of the look key has other messages waiting.
    with ThreadPoolExecutor(1) as own_thread:
        return own_thread.submit(_screenshot, meant).result()


def _screenshot(meant: int | None) -> Screenshot:
    for _ in range(_TRIES):
        with front_changes() as changes, real_pixels():
            front = top_windows.in_front()
            if front is None:
                raise PcError("No window is in front.")
            if front.handle != meant:
                raise PcError(_MOVED)
            area = _monitor_of(front.handle)
            size = fitted(area.right - area.left, area.bottom - area.top)
            with _copied(area, size) as bitmap:
                if stayed(front, top_windows.in_front(), changes()):
                    return Screenshot(_as_jpeg(bitmap), *size, app=front.app, title=front.title)
    raise PcError("The title of the window in front keeps changing. Press the key again.")


def on_picture(x: float, y: float) -> tuple[int, int]:
    """The pixel of the desktop at this place of a picture, in thousandths of its size."""
    with real_pixels():
        area = _monitor_of(top_windows.front_handle() or 0)
    width, height = area.right - area.left, area.bottom - area.top
    return area.left + round(width * x / 1000), area.top + round(height * y / 1000)


def _monitor_of(window: int) -> wintypes.RECT:
    monitor = _MonitorInfo(size=ctypes.sizeof(_MonitorInfo))
    handle = _user32.MonitorFromWindow(window, _NEAREST)
    if not _user32.GetMonitorInfoW(handle, ctypes.byref(monitor)):
        raise PcError("Windows does not say where the screen is.")
    return monitor.bounds


def stayed(before: top_windows.Front, after: top_windows.Front | None, changes: Changes) -> bool:
    """The title is checked for secret files, so it has to belong to what is in the picture.

    False if it changed, even if it is the old one again. Another window that was in front, however
    briefly, is an error: what the user wants a picture of is no longer clear.
    """
    others = changes.came_to_front - {before.handle}
    if after is None or after.handle != before.handle or others:
        raise PcError(_MOVED)
    return after.title == before.title and before.handle not in changes.renamed


def fitted(width: int, height: int) -> tuple[int, int]:
    """Scaled down, never up, to at most MAX_SIDE."""
    scale = min(1.0, MAX_SIDE / max(width, height))
    return max(1, round(width * scale)), max(1, round(height * scale))


@contextmanager
def real_pixels() -> Generator[None]:
    """Without this, Windows gives scaled coordinates and the wrong part of a scaled monitor."""
    before = _user32.SetThreadDpiAwarenessContext(_PER_MONITOR_AWARE_V2)
    try:
        yield
    finally:
        _user32.SetThreadDpiAwarenessContext(before)


@contextmanager
def _copied(area: wintypes.RECT, size: tuple[int, int]) -> Generator[int]:
    screen = _user32.GetDC(None)
    memory = _gdi32.CreateCompatibleDC(screen)
    bitmap = _gdi32.CreateCompatibleBitmap(screen, *size)
    try:
        before = _gdi32.SelectObject(memory, bitmap)
        _gdi32.SetStretchBltMode(memory, _HALFTONE)
        _gdi32.SetBrushOrgEx(memory, 0, 0, None)
        source = area.left, area.top, area.right - area.left, area.bottom - area.top
        copied = _gdi32.StretchBlt(memory, 0, 0, *size, screen, *source, _SRCCOPY_LAYERED)
        _gdi32.SelectObject(memory, before)
        if not copied:  # the lock screen, or a question by Windows itself
            raise PcError("Windows does not let Jarvis see the screen right now.")
        yield bitmap
    finally:
        _gdi32.DeleteObject(bitmap)
        _gdi32.DeleteDC(memory)
        _user32.ReleaseDC(None, screen)


def _as_jpeg(bitmap: int) -> bytes:
    token, image, stream = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    quality = wintypes.ULONG(_QUALITY)
    where = ctypes.cast(ctypes.byref(quality), ctypes.c_void_p)
    settings = _Parameters(1, _Parameter(_QUALITY_SETTING, 1, _LONG, where))
    _check(_gdiplus.GdiplusStartup(ctypes.byref(token), ctypes.byref(_Startup(1)), None))
    try:
        _check(_gdiplus.GdipCreateBitmapFromHBITMAP(bitmap, None, ctypes.byref(image)))
        _check(_ole32.CreateStreamOnHGlobal(None, True, ctypes.byref(stream)))
        _check(_gdiplus.GdipSaveImageToStream(image, stream, _JPEG, ctypes.byref(settings)))
        return _content(stream)
    finally:
        if stream:
            _release(stream)
        if image:
            _gdiplus.GdipDisposeImage(image)
        _gdiplus.GdiplusShutdown(token)


def _content(stream: ctypes.c_void_p) -> bytes:
    size, memory = ctypes.c_ulonglong(), ctypes.c_void_p()
    _check(_seek(stream, 0, _FROM_HERE, ctypes.byref(size)))
    _check(_ole32.GetHGlobalFromStream(stream, ctypes.byref(memory)))
    start = _kernel32.GlobalLock(memory)
    try:
        return ctypes.string_at(start, size.value)
    finally:
        _kernel32.GlobalUnlock(memory)


def _check(status: int) -> None:
    if status:
        raise PcError(f"The picture could not be made (error {status}).")
