"""The battery."""

from __future__ import annotations

import ctypes
from ctypes import wintypes

from jarvis.pc import Battery

_UNKNOWN = 255


class _PowerStatus(ctypes.Structure):
    _fields_ = (
        ("ACLineStatus", wintypes.BYTE),
        ("BatteryFlag", wintypes.BYTE),
        ("BatteryLifePercent", wintypes.BYTE),
        ("SystemStatusFlag", wintypes.BYTE),
        ("BatteryLifeTime", wintypes.DWORD),
        ("BatteryFullLifeTime", wintypes.DWORD),
    )


_kernel32 = ctypes.WinDLL("kernel32")
_kernel32.GetSystemPowerStatus.argtypes = (ctypes.POINTER(_PowerStatus),)


def battery() -> Battery | None:
    """None on a PC without one, or if Windows does not know."""
    status = _PowerStatus()
    if not _kernel32.GetSystemPowerStatus(ctypes.byref(status)):
        return None
    if status.BatteryLifePercent == _UNKNOWN:
        return None
    plugged_in = {0: False, 1: True}.get(status.ACLineStatus)
    return Battery(status.BatteryLifePercent, plugged_in)
