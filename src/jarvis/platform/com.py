"""Calling COM objects by hand: a few methods do not justify a dependency."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from typing import Any

RELEASE = 2


def call(this: ctypes.c_void_p, position: int, *args: Any) -> int:
    """Negative is an error."""
    return _method(this, position, *(_type_of(a) for a in args))(this, *args)


def release(this: ctypes.c_void_p) -> None:
    _method(this, RELEASE)(this)


def _type_of(arg: Any) -> Any:
    if isinstance(arg, ctypes.c_float | wintypes.BOOL):
        return type(arg)
    return ctypes.c_int if isinstance(arg, int) else ctypes.c_void_p


def _method(this: ctypes.c_void_p, position: int, *types: Any) -> Any:
    """By its place in the table the object starts with."""
    table = ctypes.cast(this, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)(table[position] or 0)
