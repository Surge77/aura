"""The buttons, links and fields of the window in front, by name, from UI Automation.

This is what screen readers use. COM is called by hand, as in sound.py. All properties come with
one question to the other program: one at a time, a web page would take minutes.
"""

from __future__ import annotations

import ctypes
import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from ctypes import wintypes

from jarvis.pc import PcError, Thing
from jarvis.platform import com, screen, top_windows

_CLASS = "FF48DBA4-60EF-4201-AA87-54103EEF594E"
_INTERFACE = "30CBE57D-D9D0-452A-AB13-7AC5AC4825EE"
_IN_PROCESS = 1
# Positions in the interfaces' method tables, from UIAutomationClient.h.
_ELEMENT_FROM_HANDLE, _CONTROL_VIEW, _CREATE_CACHE_REQUEST = 6, 18, 20
_ADD_PROPERTY = 3
_FIND_ALL_BUILD_CACHE = 8
_LENGTH, _GET_ELEMENT = 3, 4
_KIND, _NAME, _ENABLED, _OFFSCREEN, _BOUNDS = 53, 55, 60, 70, 75
_PROPERTIES = (30001, 30003, 30005, 30010, 30022)
_DESCENDANTS = 4
KINDS = {
    50000: "button",
    50002: "checkbox",
    50003: "list",
    50004: "field",
    50005: "link",
    50006: "picture",
    50007: "entry",
    50011: "menu entry",
    50013: "option",
    50019: "tab",
    50020: "text",
    50024: "entry",
    50029: "cell",
    50031: "button",
}
_MOST = 5_000

_ole32 = ctypes.WinDLL("ole32")
_ole32.CoInitializeEx.argtypes = (ctypes.c_void_p, wintypes.DWORD)
_ole32.CoCreateInstance.argtypes = (
    ctypes.c_char_p,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.c_char_p,
    ctypes.POINTER(ctypes.c_void_p),
)
_oleaut32 = ctypes.WinDLL("oleaut32")
_oleaut32.SysFreeString.argtypes = (ctypes.c_void_p,)


def things_in_front() -> list[Thing]:
    """What is visible there and has a name, in the order of the window. Takes up to a second."""
    handle = top_windows.front_handle()
    if not handle:
        raise PcError("No window is in front.")
    with ThreadPoolExecutor(1) as own_thread:  # COM and pixels are a matter of the thread
        return own_thread.submit(_things, handle).result()


def _things(handle: int) -> list[Thing]:
    _ole32.CoInitializeEx(None, 0)
    try:
        with screen.real_pixels(), _created() as automation:
            return _found(automation, handle)
    finally:
        _ole32.CoUninitialize()


def _found(automation: ctypes.c_void_p, handle: int) -> list[Thing]:
    with (
        _got(automation, _CREATE_CACHE_REQUEST) as request,
        _got(automation, _CONTROL_VIEW) as every,
        _got(automation, _ELEMENT_FROM_HANDLE, ctypes.c_void_p(handle)) as window,
    ):
        for number in _PROPERTIES:
            _call(request, _ADD_PROPERTY, number)
        with _got(window, _FIND_ALL_BUILD_CACHE, _DESCENDANTS, every, request) as found:
            count = _number(found, _LENGTH)
            things: list[Thing] = []
            for index in range(min(count, _MOST)):
                with _got(found, _GET_ELEMENT, index) as element:
                    if (thing := _thing(element)) is not None:
                        things.append(thing)
            return things


def _thing(element: ctypes.c_void_p) -> Thing | None:
    kind = KINDS.get(_number(element, _KIND))
    if kind is None or _number(element, _OFFSCREEN) or not _number(element, _ENABLED):
        return None
    area = wintypes.RECT()
    _call(element, _BOUNDS, ctypes.byref(area))
    name = " ".join(_text(element, _NAME).split())
    if not name or area.right <= area.left or area.bottom <= area.top:
        return None
    return Thing(name, kind, (area.left + area.right) // 2, (area.top + area.bottom) // 2)


def _text(element: ctypes.c_void_p, method: int) -> str:
    text = ctypes.c_void_p()
    _call(element, method, ctypes.byref(text))
    try:
        return ctypes.wstring_at(text.value) if text.value else ""
    finally:
        _oleaut32.SysFreeString(text)


def _number(thing: ctypes.c_void_p, method: int) -> int:
    number = ctypes.c_int()
    _call(thing, method, ctypes.byref(number))
    return number.value


@contextmanager
def _created() -> Generator[ctypes.c_void_p]:
    made = ctypes.c_void_p()
    ids = (uuid.UUID(_CLASS).bytes_le, uuid.UUID(_INTERFACE).bytes_le)
    if _ole32.CoCreateInstance(ids[0], None, _IN_PROCESS, ids[1], ctypes.byref(made)):
        raise PcError("Windows does not say what is in the window.")
    try:
        yield made
    finally:
        com.release(made)


@contextmanager
def _got(thing: ctypes.c_void_p, method: int, *args: object) -> Generator[ctypes.c_void_p]:
    got = ctypes.c_void_p()
    _call(thing, method, *args, ctypes.byref(got))
    if not got:
        raise PcError("Windows does not say what is in the window.")
    try:
        yield got
    finally:
        com.release(got)


def _call(thing: ctypes.c_void_p, method: int, *args: object) -> None:
    if com.call(thing, method, *args) < 0:
        raise PcError("The window did not say what is in it.")
