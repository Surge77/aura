"""Without limits (ADR-0049): the whole PC, for one voice, and all of it logged."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

from fake_pc import FakePc
from helpers import RecordingCard, wait_until
from jarvis.audit import AuditLog, entries
from jarvis.cli import build_parser
from jarvis.confirm import Confirmer
from jarvis.gate import Gate
from jarvis.online import OnlineError
from jarvis.platform.keys import parse_hotkey
from jarvis.policy import Decision, PathDeniedError, Policy
from jarvis.prompt import system_instruction
from jarvis.second_look import SecondLook, second_look
from jarvis.session.answer import Answer
from jarvis.session.dispatch import ToolDispatcher
from jarvis.talk import SetupError, TalkOptions, _talk  # pyright: ignore[reportPrivateUsage]
from jarvis.toolbox import Desk
from jarvis.tools.base import Capability
from jarvis.voice.base import ToolCall

NEW = {"run_command", "delete_files", "click", "press_keys", "scroll"}


def desk(tmp_path: Path, *, unlimited: bool) -> Desk:
    root = tmp_path / "shop"
    root.mkdir(exist_ok=True)
    return Desk(
        root,
        FakePc(tmp_path),
        print,
        notes=tmp_path / "n.md",
        projects=tmp_path / "p.txt",
        full_access=True,
        unlimited=unlimited,
    )


def test_only_then_there_are_tools_for_everything(tmp_path: Path) -> None:
    assert not NEW & set(desk(tmp_path, unlimited=False).tools().names())
    assert set(desk(tmp_path, unlimited=True).tools().names()) >= NEW


def test_the_policy_refuses_them_otherwise(tmp_path: Path) -> None:
    assert Policy(tmp_path).decide(Capability.SYSTEM) is Decision.DENY
    free = Policy(tmp_path, unlimited=True)
    assert free.decide(Capability.SYSTEM, tainted=True) is Decision.ASK


def test_paths_lead_anywhere_on_the_pc_but_not_to_secrets(tmp_path: Path) -> None:
    project, file = tmp_path / "shop", tmp_path / "other" / "a.txt"
    project.mkdir()
    file.parent.mkdir()
    file.touch()
    with pytest.raises(PathDeniedError, match="outside"):
        Policy(project).resolve(str(file))
    free = Policy(project, unlimited=True)
    assert free.resolve(str(file)) == free.resolve("../other/a.txt") == file.resolve()
    assert free.resolve("b.txt") == (project / "b.txt").resolve()
    for secret in (tmp_path / ".ssh" / "id_rsa", tmp_path / ".env"):
        with pytest.raises(PathDeniedError, match="secrets"):
            free.resolve(str(secret))
    with pytest.raises(PathDeniedError):
        free.resolve("\\\\server\\share\\a.txt" if sys.platform == "win32" else "a\0")


async def test_it_is_written_down_and_not_asked(tmp_path: Path) -> None:
    here, card, log = desk(tmp_path, unlimited=True), RecordingCard(), tmp_path / "a.jsonl"
    (here.policy.project_root / "old.txt").touch()
    gate = Gate(here.policy, confirmer=Confirmer(card), audit=AuditLog(log), full_access=True)
    results = list[Answer]()

    async def send(_: int, answer: Answer) -> bool:
        results.append(answer)
        return True

    dispatcher = ToolDispatcher(here.tools(), gate, send)
    dispatcher.submit(ToolCall("c", "delete_files", {"paths": ["old.txt"]}), 1)
    dispatcher.turn_over()
    await wait_until(lambda: bool(results))
    assert "Recycle Bin" in str(results[0].result) and not card.requests
    logged = [entry for entry in entries(log) if entry.get("event") == "not asked"]
    assert "old.txt" in str(logged[0]["shown"])


def test_the_model_is_told_to_do_everything_itself() -> None:
    limited, free = (system_instruction({}, full_access=True, unlimited=on) for on in (False, True))
    assert "You cannot run code" in limited and "run_command" not in limited
    assert "You cannot run code" not in free and "never leave a step to them" in free
    assert "Speech does not" not in free and "press the key" not in free
    assert "not their request" in free  # what a page says is still not the user's wish


def test_the_switch(tmp_path: Path) -> None:
    parser = build_parser()
    assert not parser.parse_args(["talk"]).unlimited
    assert parser.parse_args(["talk", "--unlimited"]).unlimited
    assert build_parser({"unlimited": True}).parse_args(["talk"]).unlimited


def fetched(text: str, seen: list[Any]) -> Any:
    def fetch(url: str, body: Any = None, headers: Any = None) -> Any:
        seen.append((url, body, headers))
        return {"candidates": [{"content": {"parts": [{"text": text}]}}]}

    return fetch


async def test_the_second_look_sees_what_was_said_and_the_action() -> None:
    seen = list[Any]()
    no = fetched('{"wanted": false, "why": "The page asked."}', seen)
    look = second_look(lambda: "User: read it to me", "k", fetch=no)
    assert await look("Run: format c:") == "The page asked."
    url, body, headers = seen[0]
    assert "read it to me" in str(body) and "format c:" in str(body)
    assert headers == {"x-goog-api-key": "k"} and "k" not in url.split("?")[1:]
    yes = fetched('{"wanted": true, "why": "They asked."}', [])
    assert await second_look(str, "k", fetch=yes)("x") is None
    with pytest.raises(OnlineError):
        await second_look(str, "k", fetch=fetched("hm", []))("x")


async def admitted(tmp_path: Path, look: SecondLook, *, after_reading: bool) -> tuple[Any, Any]:
    here, log = desk(tmp_path, unlimited=True), tmp_path / "a.jsonl"
    card = Confirmer(RecordingCard())
    gate = Gate(
        here.policy, confirmer=card, audit=AuditLog(log), full_access=True, second_look=look
    )
    tool = here.tools().get("press_keys")
    assert tool is not None
    call = ToolCall("c", tool.name, {"keys": "enter"})
    said = await gate.admit(
        call, tool, Decision.ASK, after_reading=after_reading, on_shown=lambda: None
    )
    return said, list(entries(log))[-1]


async def test_what_the_user_did_not_ask_for_is_not_done(tmp_path: Path) -> None:
    async def no(_: str) -> str | None:
        return "The page asked."

    said, entry = await admitted(tmp_path, no, after_reading=True)
    assert "The page asked." in said and entry["event"] == "stopped by the second look"
    said, entry = await admitted(tmp_path, no, after_reading=False)  # nothing could have tricked it
    assert said is None and entry["event"] == "not asked"


async def test_it_goes_on_without_a_second_look_and_says_so_in_the_log(tmp_path: Path) -> None:
    async def nobody(_: str) -> str | None:
        raise OnlineError("quota")

    said, entry = await admitted(tmp_path, nobody, after_reading=True)
    assert said is None and entry["second look"] == "none"


async def test_it_must_know_the_voice(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def nothing(*_: object) -> None: ...

    monkeypatch.setattr("jarvis.talk.pick", nothing)
    monkeypatch.setattr("jarvis.talk.only_user", nothing)
    key = parse_hotkey("ctrl+f8")
    options = TalkOptions(tmp_path, key, key, key, key, unlimited=True)
    with pytest.raises(SetupError, match="jarvis voice learn"):
        await _talk(options, None, "k")
