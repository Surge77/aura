from __future__ import annotations

import pytest

from jarvis.platform.shell import open_url
from jarvis.tools.base import Previewed, ToolError
from jarvis.tools.web import OpenLink, address


@pytest.mark.parametrize(
    ("given", "opened"),
    [
        ("https://github.com/Surge77", "https://github.com/Surge77"),
        ("github.com", "https://github.com/"),
        ("HTTP://LocalHost:3000/a?b=1#c", "http://localhost:3000/a?b=1#c"),
        ("http://[::1]:8000/", "http://[::1]:8000/"),
        ("https://example.com/a%20b?q=x%26y", "https://example.com/a%20b?q=x%26y"),
        ('https://example.com/"><é', "https://example.com/%22%3E%3C%C3%A9"),
        ("https://\u0440\u0430ypal.com/", "https://xn--ypal-43d9g.com/"),  # Cyrillic r and a
    ],
)
def test_one_plain_spelling(given: str, opened: str) -> None:
    assert address(given) == opened
    assert address(opened) == opened


@pytest.mark.parametrize(
    "url",
    [
        None,
        " ",
        "javascript:alert(1)",
        "file:///C:/Windows/system32/calc.exe",
        "ms-settings:privacy",
        "https://bank.com@evil.com/",
        "https://evil.com\\.bank.com/",
        "https://bank.com/\u202egnp.exe",
        "https://bank.com/\nx",
        "https://bank.com:port/",
        "https://a..b/",
        "https:///path",
        "https://exa mple.com",
        "https://" + "a" * 2_000 + ".com",
    ],
)
def test_tricky_addresses_are_refused(url: str | None) -> None:
    with pytest.raises(ToolError):
        address(url)


async def test_it_opens_exactly_what_it_showed() -> None:
    opened: list[str] = []
    tool = OpenLink(opened.append)
    assert isinstance(tool, Previewed)

    shown = tool.preview({"url": "Example.com/a b".replace(" ", "%20")})
    result = await tool.run({"url": "Example.com/a%20b"})

    assert shown.endswith(f"\n{opened[0]}")
    assert opened == ["https://example.com/a%20b"]
    assert "cannot see" in result.output


async def test_windows_refusing_is_explained() -> None:
    def fail(url: str) -> None:
        raise OSError(1155, "No application is associated")

    with pytest.raises(ToolError, match="No application"):
        await OpenLink(fail).run({"url": "https://example.com"})


@pytest.mark.parametrize("target", ["calc.exe", "file:///C:/x", "ms-settings:"])
def test_only_web_addresses_are_handed_to_windows(target: str) -> None:
    with pytest.raises(ValueError, match="not a web address"):
        open_url(target)
