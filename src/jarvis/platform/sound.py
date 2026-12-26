"""The volume of Windows' default speaker, which devices are the default, and the media keys.

The volume goes through Core Audio (COM, called by hand: two interfaces do not justify a
dependency). The media keys are three fixed codes. Jarvis never sends a key the model chose: that
could be the approval key (ADR-0027).
"""

from __future__ import annotations

import ctypes
import uuid
from collections.abc import Generator
from contextlib import contextmanager
from ctypes import wintypes
from typing import Any

from jarvis.pc import MediaKey, PcError, Volume

_VK = {MediaKey.NEXT: 0xB0, MediaKey.PREVIOUS: 0xB1, MediaKey.PLAY_PAUSE: 0xB3}
_KEYEVENTF_EXTENDEDKEY = 0x1
_KEYEVENTF_KEYUP = 0x2

_CLSCTX_ALL = 23
_RENDER, _CAPTURE, _MULTIMEDIA = 0, 1, 1
_ENUMERATOR = "BCDE0395-E52F-467C-8E3D-C4579291692E"
_IENUMERATOR = "A95664D2-9614-4F35-A746-DE8DB63617E6"
_IENDPOINT_VOLUME = "5CDF2C82-841E-4546-9722-0CF74078229A"
# Positions in the interfaces' method tables, from mmdeviceapi.h and endpointvolume.h.
_RELEASE = 2
_GET_DEFAULT_ENDPOINT = 4
_ACTIVATE, _GET_ID = 3, 5
_SET_LEVEL, _GET_LEVEL, _SET_MUTE, _GET_MUTE = 7, 9, 14, 15

_user32 = ctypes.WinDLL("user32")
_user32.keybd_event.argtypes = (
    wintypes.BYTE,
    wintypes.BYTE,
    wintypes.DWORD,
    ctypes.c_size_t,
)
_ole32 = ctypes.WinDLL("ole32")
_ole32.CoInitializeEx.argtypes = (ctypes.c_void_p, wintypes.DWORD)
_ole32.CoCreateInstance.argtypes = (
    ctypes.c_char_p,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.c_char_p,
    ctypes.POINTER(ctypes.c_void_p),
)
_ole32.CoTaskMemFree.argtypes = (ctypes.c_void_p,)
_ole32.CoTaskMemFree.restype = None


def default_devices() -> tuple[str, str]:
    """What Windows calls its default microphone and speaker; empty where there is none."""
    return _default(_CAPTURE), _default(_RENDER)


def _default(kind: int) -> str:
    try:
        with _device(kind) as device:
            name = ctypes.c_void_p()
            _call(device, _GET_ID, ctypes.byref(name))
            try:
                return ctypes.wstring_at(name.value or 0) if name.value else ""
            finally:
                _ole32.CoTaskMemFree(name)
    except PcError:
        return ""


def volume() -> Volume:
    with _endpoint() as speaker:
        level, muted = ctypes.c_float(), wintypes.BOOL()
        _call(speaker, _GET_LEVEL, ctypes.byref(level))
        _call(speaker, _GET_MUTE, ctypes.byref(muted))
        return Volume(round(level.value * 100), bool(muted.value))


def set_volume(percent: int | None = None, muted: bool | None = None) -> None:
    with _endpoint() as speaker:
        if percent is not None:
            level = ctypes.c_float(min(max(percent, 0), 100) / 100)
            _call(speaker, _SET_LEVEL, level, None)
        if muted is not None:
            _call(speaker, _SET_MUTE, wintypes.BOOL(muted), None)


def press_media(key: MediaKey) -> None:
    for flags in (0, _KEYEVENTF_KEYUP):
        _user32.keybd_event(_VK[key], 0, _KEYEVENTF_EXTENDEDKEY | flags, 0)


@contextmanager
def _endpoint() -> Generator[ctypes.c_void_p]:
    """The default speaker's volume control."""
    with _device(_RENDER) as device:
        control, wanted = ctypes.c_void_p(), _guid(_IENDPOINT_VOLUME)
        _call(device, _ACTIVATE, wanted, _CLSCTX_ALL, None, ctypes.byref(control))
        try:
            yield control
        finally:
            _method(control, _RELEASE)(control)


@contextmanager
def _device(kind: int) -> Generator[ctypes.c_void_p]:
    """Windows' default device, on whichever thread this runs."""
    initialised = _ole32.CoInitializeEx(None, 0) >= 0  # < 0: the thread has COM its own way
    held: list[ctypes.c_void_p] = []
    try:
        enumerator = ctypes.c_void_p()
        _check(
            _ole32.CoCreateInstance(
                _guid(_ENUMERATOR), None, _CLSCTX_ALL, _guid(_IENUMERATOR), enumerator
            )
        )
        held.append(enumerator)
        device = ctypes.c_void_p()
        _call(enumerator, _GET_DEFAULT_ENDPOINT, kind, _MULTIMEDIA, ctypes.byref(device))
        held.append(device)
        yield device
    finally:
        for pointer in reversed(held):
            _method(pointer, _RELEASE)(pointer)
        if initialised:
            _ole32.CoUninitialize()


def _call(this: ctypes.c_void_p, position: int, *args: Any) -> None:
    _check(_method(this, position, *(_type_of(a) for a in args))(this, *args))


def _type_of(arg: Any) -> Any:
    if isinstance(arg, ctypes.c_float | wintypes.BOOL):
        return type(arg)
    return ctypes.c_int if isinstance(arg, int) else ctypes.c_void_p


def _method(this: ctypes.c_void_p, position: int, *types: Any) -> Any:
    """A method of a COM object, by its place in the table the object starts with."""
    table = ctypes.cast(this, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)(table[position] or 0)


def _check(result: int) -> None:
    if result < 0:
        raise PcError("Windows gives no access to the speaker's volume.")


def _guid(text: str) -> bytes:
    return uuid.UUID(text).bytes_le
