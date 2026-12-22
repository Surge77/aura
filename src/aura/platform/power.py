"""The battery."""

from __future__ import annotations

import ctypes
from ctypes import wintypes

from aura.pc import Battery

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
    return Battery(status.BatteryLifePercent, status.ACLineStatus == 1)
