from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from fake_pc import FakePc
from jarvis.pc import Window
from jarvis.tools.apps import OpenApp, StartMenu
from jarvis.tools.base import Capability, ToolError
from jarvis.tools.type_text import TypeText

NOTEPAD, CHAT = Window(1, "Notepad", "Notepad"), Window(2, "WhatsApp", "WhatsApp")


@pytest.fixture
def pc(tmp_path: Path) -> FakePc:
    return FakePc(tmp_path, windows=[NOTEPAD, CHAT])


def test_it_can_run_a_command_so_it_needs_the_key(pc: FakePc) -> None:
    assert TypeText(pc, print).capability is Capability.EXECUTE


async def test_the_user_sees_where_and_what(pc: FakePc) -> None:
    tool = TypeText(pc, print)
    args = {"text": "Dear Priya,\r\nsee you.", "enter": True}
    shown, mark = tool.snapshot(args)
    assert shown == "Type into Notepad:\n> Dear Priya,\n> see you.\nand press Enter"
    result = await tool.run(args)
    assert pc.did == ["front 1", "type 1 'Dear Priya,\\nsee you.' enter"]
    assert result.output == "It is typed into Notepad."
    pc.windows.reverse()
    assert tool.snapshot(args)[1] != mark  # they clicked elsewhere: not what they allowed


async def test_into_an_app_that_is_still_opening(pc: FakePc) -> None:
    pc.windows = [CHAT]
    tool = TypeText(pc, print)
    typing = asyncio.create_task(tool.run({"text": "hello", "app": "notepad"}))
    await asyncio.sleep(0.05)
    assert pc.did == []  # not into what is in front
    pc.windows = [CHAT, NOTEPAD]
    await typing
    assert pc.did == ["front 1", "type 1 'hello'"]
    with pytest.raises(ToolError, match="No window of 'excel'"):
        await TypeText(pc, print, opening_s=0).run({"text": "hello", "app": "excel"})


async def test_after_opening_an_app_it_is_meant(pc: FakePc) -> None:
    """The model says "open Notepad", and in the same breath what to write, without saying where."""
    pc.windows = [CHAT]
    menu = StartMenu(pc)
    opens = OpenApp(pc, menu, print)
    tool = TypeText(pc, print, opens.in_front_before)
    assert tool.snapshot({"text": "milk"})[0].startswith("Type into WhatsApp")
    await opens.run({"name": "notepad"})
    assert "just been opened" in tool.snapshot({"text": "milk"})[0]
    typing = asyncio.create_task(tool.run({"text": "milk"}))
    await asyncio.sleep(0.05)
    pc.windows = [NOTEPAD, CHAT]
    await typing
    assert pc.did[-1] == "type 1 'milk'"


async def test_a_repeated_call_types_once(pc: FakePc) -> None:
    tool = TypeText(pc, print)
    for _ in range(3):
        await tool.run({"text": "hello"})
    assert len(pc.did) == 2


async def test_only_characters_are_typed(pc: FakePc) -> None:
    """A tab or an Escape does something in a program, and is not on the card."""
    await TypeText(pc, print).run({"text": "a\tb\x1bc"})
    assert pc.did[-1] == "type 1 'a b c'"
    for text in ("", " \n", 5, "x" * 3000):
        with pytest.raises(ToolError):
            TypeText(pc, print).snapshot({"text": text})
