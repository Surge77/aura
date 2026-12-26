from __future__ import annotations

from pathlib import Path

import pytest

from jarvis.tools.never import refusal, too_much

ENV = {
    "SYSTEMROOT": r"C:\Windows",
    "USERPROFILE": r"C:\Users\me",
    "APPDATA": r"C:\Users\me\AppData\Roaming",
    "PROGRAMFILES": r"C:\Program Files",
}


@pytest.mark.parametrize(
    "command",
    [
        "Format-Volume -DriveLetter D",
        "format d: /q",
        "Get-Disk 1 | Clear-Disk -RemoveData",
        "bcdedit /set safeboot minimal",
        "echo hi; vssadmin delete shadows /all",
    ],
)
def test_no_disk_is_wiped(command: str) -> None:
    assert "never wipes" in str(refusal(command))


@pytest.mark.parametrize(
    "command",
    [
        "Remove-Item C:\\x -Recurse -Force",
        "Get-ChildItem *.log | Remove-Item",
        "gci | % { rm $_ }",
        "cd x; del a.txt",
        "rmdir /s old",
    ],
)
def test_files_go_through_the_recycle_bin(command: str) -> None:
    assert "delete_files" in str(refusal(command))


@pytest.mark.parametrize("file", ["voice.json", "settings.toml", "audit.jsonl"])
def test_its_own_files_are_not_touched(file: str) -> None:
    assert "own files" in str(refusal(f'Set-Content "$env:APPDATA\\jarvis\\{file}" x'))


@pytest.mark.parametrize(
    "command",
    [
        "git rm --cached x",
        "docker rm web",
        "Get-Process | Format-Table",
        "Remove-Item Env:FOO",
        "Remove-Item HKCU:\\Software\\Old",
        "winget install --id VideoLAN.VLC -e",
        "Get-Content jarvis\\README.md",
        "Format-Hex a.bin",
    ],
)
def test_everything_else_runs(command: str) -> None:
    assert refusal(command) is None


@pytest.mark.parametrize(
    "path",
    [
        "C:\\",
        "D:\\",
        r"c:\windows\System32",
        r"C:\Users",
        r"C:\Users\Me",
        r"C:\Users\me\AppData",
        r"C:\Program Files",
    ],
)
def test_too_much_would_be_gone(path: str) -> None:
    assert too_much(Path(path), ENV)


@pytest.mark.parametrize("path", [r"C:\Users\me\old", r"C:\Program Files\Old App", r"D:\films"])
def test_a_folder_may_go(path: str) -> None:
    assert not too_much(Path(path), ENV)
