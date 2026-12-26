"""Runs a program so that nothing it starts outlives it.

A virtual environment's python.exe, and npm, start the real work as a child. Ending the first
process would leave that child running, so all of them go into a Windows job that ends as one. The
program is started suspended and runs only once it is in the job: no job, no run.
"""

from __future__ import annotations

import asyncio
import ctypes
import subprocess
from collections.abc import AsyncGenerator, Callable, Generator, Mapping, Sequence
from contextlib import asynccontextmanager, contextmanager, suppress
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path

_KILL_ON_CLOSE = 0x2000
_EXTENDED_LIMITS = 9
_CREATE_SUSPENDED = 0x0004
_TO_ASSIGN_AND_RESUME = 0x0100 | 0x0001 | 0x0800  # set quota, terminate, suspend and resume
_POLL_S = 0.05
_LAST_WORDS_S = 1.0  # for output still on its way, if a child that stays keeps it open
_CHUNK = 64 * 1024
_KEPT = 256 * 1024  # bytes at the start, and as many at the end
_LONGEST_LINE = 8 * 1024 * 1024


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
# ResumeThread is the documented way, but asyncio does not keep the handle of the first thread.
_ntdll = ctypes.WinDLL("ntdll")
_ntdll.NtResumeProcess.argtypes = (wintypes.HANDLE,)
_ntdll.NtResumeProcess.restype = ctypes.c_long  # an NTSTATUS: negative is an error


@dataclass(frozen=True)
class Finished:
    code: int
    output: str  # both streams, in order; the middle is left out if there is very much


async def run(
    command: Sequence[str], cwd: Path, env: Mapping[str, str], *, leave_children: bool = False
) -> Finished:
    """Run it to its end. Cancelling ends it, with everything it started. OSError if it cannot
    start, or not in a way that it can be ended. `leave_children`: what it has started, and is
    still running at its end, goes on."""
    process = await asyncio.create_subprocess_exec(
        *command,
        cwd=cwd,
        env=dict(env),
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW | _CREATE_SUSPENDED,
    )
    if process.stdout is None:
        raise OSError("no output")
    output = _Output()
    reading = asyncio.create_task(output.read(process.stdout))
    try:
        with _job(process.pid) as let_go:
            # process.wait() would also wait for the output, which a child left behind keeps open.
            while process.returncode is None:  # noqa: ASYNC110
                await asyncio.sleep(_POLL_S)
            if leave_children:
                let_go()
        # The job is closed: what was left running is gone, and lets go of the output.
        await asyncio.wait([reading], timeout=_LAST_WORDS_S if leave_children else None)
        return Finished(process.returncode, output.text())
    finally:
        reading.cancel()
        if process.returncode is None:
            process.kill()
            await process.wait()


@dataclass(frozen=True)
class Pipes:
    to: asyncio.StreamWriter
    lines: asyncio.StreamReader  # its standard output


@asynccontextmanager
async def talking(
    command: Sequence[str], cwd: Path, env: Mapping[str, str]
) -> AsyncGenerator[Pipes]:
    """A program to talk with. It ends, with everything it started, when the block does. OSError
    as in `run`."""
    process = await asyncio.create_subprocess_exec(
        *command,
        cwd=cwd,
        env=dict(env),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        limit=_LONGEST_LINE,
        creationflags=subprocess.CREATE_NO_WINDOW | _CREATE_SUSPENDED,
    )
    try:
        if process.stdin is None or process.stdout is None:
            raise OSError("no pipes")
        with _job(process.pid):
            yield Pipes(process.stdin, process.stdout)
    finally:
        if process.returncode is None:
            with suppress(ProcessLookupError):  # it has just ended with its job
                process.kill()
            await process.wait()


@contextmanager
def _job(pid: int) -> Generator[Callable[[], None]]:
    """Puts the suspended process into a job, lets it run, and ends all of the job at the end,
    unless what this yields has been called."""
    job = _worked(_kernel32.CreateJobObjectW(None, None))

    def at_close(flags: int) -> None:
        limits = _Limits(flags=flags)
        size = ctypes.sizeof(limits)
        _worked(
            _kernel32.SetInformationJobObject(job, _EXTENDED_LIMITS, ctypes.byref(limits), size)
        )

    try:
        at_close(_KILL_ON_CLOSE)
        process = _worked(_kernel32.OpenProcess(_TO_ASSIGN_AND_RESUME, False, pid))
        try:
            _worked(_kernel32.AssignProcessToJobObject(job, process))
            if _ntdll.NtResumeProcess(process) < 0:
                raise OSError(0, "Windows did not let it run")
        finally:
            _kernel32.CloseHandle(process)
        yield lambda: at_close(0)
    finally:
        _kernel32.CloseHandle(job)


def _worked(result: int | None) -> int:
    if not result:
        raise ctypes.WinError(ctypes.get_last_error())
    return result


class _Output:
    """The start and the end of what a program prints."""

    def __init__(self) -> None:
        self._start, self._end, self._cut = bytearray(), bytearray(), False

    async def read(self, stream: asyncio.StreamReader) -> None:
        while chunk := await stream.read(_CHUNK):
            room = _KEPT - len(self._start)
            self._start += chunk[:room]
            self._end += chunk[room:]
            if len(self._end) > 2 * _KEPT:
                del self._end[:-_KEPT]
                self._cut = True

    def text(self) -> str:
        middle = b"\n... (output left out)\n" if self._cut else b""
        return (self._start + middle + self._end).decode("utf-8", errors="replace")
