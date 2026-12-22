"""Runs a program so that nothing it starts outlives it.

A virtual environment's python.exe, and npm, start the real work as a child. Ending the first
process would leave that child running, so all of them go into a Windows job that ends as one.
"""

from __future__ import annotations

import asyncio
import ctypes
import logging
import subprocess
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

_KILL_ON_CLOSE = 0x2000
_EXTENDED_LIMITS = 9
_SET_QUOTA_AND_TERMINATE = 0x0101
_POLL_S = 0.05
_CHUNK = 64 * 1024
_KEPT = 256 * 1024  # bytes at the start, and as many at the end


class _Limits(ctypes.Structure):
    _fields_ = (
        ("process_time", ctypes.c_int64),
        ("job_time", ctypes.c_int64),
        ("flags", wintypes.DWORD),
        ("min_working_set", ctypes.c_size_t),
        ("max_working_set", ctypes.c_size_t),
        ("active_processes", wintypes.DWORD),
        ("affinity", ctypes.c_size_t),
        ("priority", wintypes.DWORD),
        ("scheduling", wintypes.DWORD),
        ("io", ctypes.c_uint64 * 6),
        ("memory", ctypes.c_size_t * 4),
    )


_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
_kernel32.CreateJobObjectW.restype = wintypes.HANDLE
_kernel32.SetInformationJobObject.argtypes = (
    wintypes.HANDLE,
    ctypes.c_int,
    ctypes.c_void_p,
    wintypes.DWORD,
)
_kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
_kernel32.OpenProcess.restype = wintypes.HANDLE
_kernel32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
_kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)


@dataclass(frozen=True)
class Finished:
    code: int
    output: str  # both streams, in order; the middle is left out if there is very much


async def run(command: Sequence[str], cwd: Path, env: Mapping[str, str]) -> Finished:
    """Run it to its end. Cancelling ends it, with everything it started. OSError if it cannot
    start."""
    process = await asyncio.create_subprocess_exec(
        *command,
        cwd=cwd,
        env=dict(env),
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if process.stdout is None:
        raise OSError("no output")
    reading = asyncio.create_task(_read(process.stdout))
    try:
        with _job(process.pid):
            # process.wait() would also wait for the output, which a child left behind keeps open.
            while process.returncode is None:  # noqa: ASYNC110
                await asyncio.sleep(_POLL_S)
        code = process.returncode
        # The job is closed: what was left running is gone, and lets go of the output.
        return Finished(code, await reading)
    finally:
        reading.cancel()
        if process.returncode is None:
            process.kill()
            await process.wait()


@contextmanager
def _job(pid: int) -> Generator[None]:
    job = _kernel32.CreateJobObjectW(None, None)
    try:
        limits = _Limits(flags=_KILL_ON_CLOSE)
        size = ctypes.sizeof(limits)
        _kernel32.SetInformationJobObject(job, _EXTENDED_LIMITS, ctypes.byref(limits), size)
        process = _kernel32.OpenProcess(_SET_QUOTA_AND_TERMINATE, False, pid)
        if not (process and _kernel32.AssignProcessToJobObject(job, process)):
            log.warning("What the program starts may outlive it: %d", ctypes.get_last_error())
        if process:
            _kernel32.CloseHandle(process)
        yield
    finally:
        _kernel32.CloseHandle(job)


async def _read(stream: asyncio.StreamReader) -> str:
    start, end, cut = bytearray(), bytearray(), False
    while chunk := await stream.read(_CHUNK):
        room = _KEPT - len(start)
        start += chunk[:room]
        end += chunk[room:]
        if len(end) > 2 * _KEPT:
            del end[:-_KEPT]
            cut = True
    middle = b"\n... (output left out)\n" if cut else b""
    return (start + middle + end).decode("utf-8", errors="replace")
