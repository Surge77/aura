"""Finds what the user named out loud among things with written names.

"chrome" is Google Chrome, not Google Chrome Dev; "web storm" is WebStorm; "vlc" could be three
entries. What is not clear is not guessed: the model gets the choices, and picks or asks.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from difflib import get_close_matches

MAX_CHOICES = 6
_SIMILAR = 0.72  # "calender" is Calendar; "vs code" is not Discord
_WORD = re.compile(r"\w+")
_SIGN = re.compile(r"[+#]")  # if they are said, they are meant: Notepad is not Notepad++


@dataclass(frozen=True)
class Found[T]:
    item: T | None
    choices: tuple[str, ...] = ()  # when there is no clear one: names that come close


def find[T](said: str, named: Iterable[tuple[str, T]], *, spare_words: int = 1) -> Found[T]:
    """The one item `said` names. An item may be listed under several names.

    A name fits if it is what was said, however it is spaced, or has all its words and at most
    `spare_words` others. The one with the fewest others wins, if there is only one. So does
    "VS Code" for Visual Studio Code.
    """
    wanted = _words(said)
    if not wanted:
        return Found(None)
    joined = "".join(wanted)
    entries = [(name, _words(name), item) for name, item in named]
    for name, _, item in entries:
        if name.casefold() == said.strip().casefold():  # Notepad++ has the same words as Notepad
            return Found(item)
    signs = _SIGN.findall(said)
    signed = [entry for entry in entries if not signs or _SIGN.findall(entry[0]) == signs]
    for _, words, item in signed:
        if "".join(words) == joined:
            return Found(item)

    holding = _holding(wanted, signed)
    if holding and holding[0][0] <= spare_words:
        fits = [item for spare, _, item in holding if spare == holding[0][0]]
    else:
        fits = [item for _, words, item in signed if joined in _shortened(words)]
    if fits and all(item == fits[0] for item in fits):
        return Found(fits[0])

    close = [name for _, name, _ in _holding(wanted, entries)]
    close += [name for name, words, _ in entries if joined in "".join(words)]
    spelled = {"".join(words): name for name, words, _ in entries}
    close += [spelled[s] for s in get_close_matches(joined, spelled, MAX_CHOICES, _SIMILAR)]
    return Found(None, tuple(dict.fromkeys(close))[:MAX_CHOICES])


def _holding[T](
    wanted: list[str], entries: list[tuple[str, list[str], T]]
) -> list[tuple[int, str, T]]:
    """Names with all the words, and how many others they have, the fewest first."""
    found = [
        (len(words) - len(wanted), name, item)
        for name, words, item in entries
        if set(wanted) <= set(words)
    ]
    return sorted(found, key=lambda entry: entry[:2])


def find_only[T](said: str, named: Iterable[tuple[str, T]], *, spare_words: int = 1) -> Found[T]:
    """The same where two things with one name are different things: then neither is taken."""
    entries = list(named)
    first = find(said, entries, spare_words=spare_words)
    last = find(said, reversed(entries), spare_words=spare_words)
    return first if first.item == last.item else Found(None)


def same(one: str, other: str) -> bool:
    return _words(one) == _words(other)


def _words(text: str) -> list[str]:
    return _WORD.findall(text.casefold())


def _shortened(words: list[str]) -> set[str]:
    """The name with its first words, two or more, cut to their initials."""
    initials = "".join(word[0] for word in words)
    return {initials[:n] + "".join(words[n:]) for n in range(2, len(words) + 1)}
