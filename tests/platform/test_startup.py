"""On the real Windows, in a registry key and a folder of the test's own."""

from __future__ import annotations

import ctypes
import subprocess
import sys
import uuid
import winreg
from collections.abc import Generator
from contextlib import suppress
from pathlib import Path

import pytest

from jarvis import commands, saved
from jarvis.platform import startup
from jarvis.platform.single import alone


@pytest.fixture
def run_key() -> Generator[str]:
    key = rf"Software\jarvis-test-{uuid.uuid4().hex}"
    yield key
    with suppress(FileNotFoundError):
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)


def test_on_and_off(run_key: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPDATA", str(tmp_path))
    link = startup.shortcut_path()
    link.parent.mkdir(parents=True)
    startup.turn_off(run_key=run_key)  # not on yet: nothing to complain about
    assert startup.command_at_login(run_key=run_key) is None

    startup.turn_on(tmp_path / "it's an icon.ico", run_key=run_key)
    command = startup.command_at_login(run_key=run_key)
    assert command == f'"{startup.program()}" -I -m jarvis.windowless --at-login'
    written = link.read_bytes()
    assert "-I -m jarvis.windowless".encode("utf-16-le") in written
    assert "it's an icon.ico".encode("utf-16-le") in written

    startup.turn_on(tmp_path / "icon.ico", run_key=run_key, at_login=False)
    assert startup.command_at_login(run_key=run_key) is None  # a task does that
    assert link.exists()

    startup.turn_off(run_key=run_key)
    assert startup.command_at_login(run_key=run_key) is None
    assert not link.exists()


def test_it_runs_the_python_without_a_window(
    run_key: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APPDATA", str(tmp_path))
    startup.shortcut_path().parent.mkdir(parents=True)
    startup.turn_on(tmp_path / "icon.ico", run_key=run_key)
    program = startup.program()
    assert program.parent == Path(sys.executable).parent
    start = program.read_bytes()[:4096]
    header = int.from_bytes(start[0x3C:0x40], "little")
    assert int.from_bytes(start[header + 0x5C : header + 0x5E], "little") == 2  # not a console

    says = tmp_path / "says.txt"
    script = "import sys, jarvis; open(sys.argv[1], 'w').write(sys.prefix)"
    subprocess.run([str(program), "-I", "-c", script, str(says)], check=True, timeout=30)  # noqa: S603
    assert says.read_text() == sys.prefix  # with everything that is installed here


def test_it_must_know_where_to_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def never(icon: Path) -> None:
        pytest.fail("it was turned on")

    file = tmp_path / "settings.toml"
    monkeypatch.setattr(startup, "turn_on", never)
    assert commands.change_startup(file, on=True) == 1
    assert "--save" in capsys.readouterr().err

    saved.save(file, {"root": str(tmp_path)})
    monkeypatch.setattr(commands, "find_spec", lambda _: None)  # pyright: ignore
    assert commands.change_startup(file, on=True) == 1
    assert "--extra hud" in capsys.readouterr().err


def test_only_one_at_a_time() -> None:
    name = rf"Local\jarvis-test-{uuid.uuid4().hex}"
    with alone(name) as first, alone(name) as second:
        assert first
        assert not second
    with alone(name) as again:
        assert again


def test_one_that_runs_as_administrator_counts_too() -> None:
    """Windows then refuses the name instead of saying that it is taken."""

    class Security(ctypes.Structure):
        _fields_ = (
            ("size", ctypes.c_uint32),
            ("descriptor", ctypes.c_void_p),
            ("inherit", ctypes.c_int),
        )

    kernel32, advapi32 = ctypes.WinDLL("kernel32"), ctypes.WinDLL("advapi32")
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
    descriptor = ctypes.c_void_p()
    only_windows = "D:(A;;GA;;;SY)"
    assert advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(
        only_windows, 1, ctypes.byref(descriptor), None
    )
    security = Security(ctypes.sizeof(Security), descriptor, 0)
    name = rf"Local\jarvis-test-{uuid.uuid4().hex}"
    other = kernel32.CreateMutexW(ctypes.byref(security), 0, name)
    assert other
    try:
        with alone(name) as first:
            assert not first
    finally:
        kernel32.CloseHandle(other)
