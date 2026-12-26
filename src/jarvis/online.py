"""Questions to the few web services Jarvis uses. The addresses are fixed in the code: no tool can
have Jarvis fetch an address of its own.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from email.message import Message
from http.client import HTTPException
from typing import IO, Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

TIMEOUT_S = 7.0
MAX_BYTES = 1_000_000


class OnlineError(Exception):
    """No usable answer. `status`: what the service said, None if it could not be reached."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class Fetch(Protocol):
    def __call__(
        self, url: str, body: Mapping[str, Any] | None = None, headers: Mapping[str, str] = ...
    ) -> Any: ...


class _StayThere(HTTPRedirectHandler):
    """urllib would take the key along to wherever it is sent."""

    def redirect_request(
        self, req: Request, fp: IO[bytes], code: int, msg: str, headers: Message, newurl: str
    ) -> None:
        return None


_OPENER = build_opener(_StayThere)


def fetch(
    url: str,
    body: Mapping[str, Any] | None = None,
    headers: Mapping[str, str] | None = None,
    *,
    timeout_s: float = TIMEOUT_S,
) -> Any:
    """The JSON answer to a GET, or to a POST if there is a body. Blocks; OnlineError."""
    if not url.startswith("https://"):
        raise ValueError("only https")
    data = None if body is None else json.dumps(body).encode()
    asked = Request(url, data, {"Accept": "application/json", **(headers or {})})  # noqa: S310 - https
    if data is not None:
        asked.add_header("Content-Type", "application/json")
    host = asked.host
    try:
        with _OPENER.open(asked, timeout=timeout_s) as answer:
            text = answer.read(MAX_BYTES + 1)
    except HTTPError as exc:
        exc.close()
        raise OnlineError(f"{host} answered with error {exc.code}.", exc.code) from exc
    except (URLError, HTTPException, OSError) as exc:  # a timeout is an OSError
        raise OnlineError(f"{host} cannot be reached. Is the PC online?") from exc
    if len(text) > MAX_BYTES:
        raise OnlineError(f"{host} sent too much.")
    try:
        return json.loads(text)
    except ValueError as exc:
        raise OnlineError(f"{host} sent something unreadable.") from exc
