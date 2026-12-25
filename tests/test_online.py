"""Against a server on this PC: urllib's own behaviour is what matters here."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from urllib.request import OpenerDirector, Request

import pytest

from jarvis import online
from jarvis.online import OnlineError, fetch


class Service(BaseHTTPRequestHandler):
    asked: list[tuple[str, str | None, bytes]]

    def do_GET(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        self.asked.append((self.path, self.headers.get("Authorization"), self.rfile.read(length)))
        status = {"/moved": 302, "/busy": 429}.get(self.path, 200)
        self.send_response(status)
        if status == 302:
            self.send_header("Location", "/elsewhere")
        self.end_headers()
        bodies = {"/html": b"<html>", "/long": b" " * (online.MAX_BYTES + 1)}
        self.wfile.write(bodies.get(self.path, json.dumps({"path": self.path}).encode()))

    do_POST = do_GET  # noqa: N815 - the name http.server looks for

    def log_message(self, format: str, *args: Any) -> None: ...


@pytest.fixture
def service(monkeypatch: pytest.MonkeyPatch) -> Iterator[type[Service]]:
    """https://service/... is answered by a server on this PC."""
    Service.asked = []
    server = HTTPServer(("127.0.0.1", 0), Service)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    opening = OpenerDirector.open

    def here(self: OpenerDirector, asked: Request, *args: Any, **kwargs: Any) -> Any:
        asked.full_url = f"http://127.0.0.1:{server.server_port}{asked.selector}"
        return opening(self, asked, *args, **kwargs)

    monkeypatch.setattr(OpenerDirector, "open", here)
    yield Service
    server.shutdown()
    server.server_close()


def test_it_asks_and_reads_the_answer(service: type[Service]) -> None:
    assert fetch("https://service/a?b=1") == {"path": "/a?b=1"}
    fetch("https://service/b", {"query": "é"}, {"Authorization": "Bearer key"})
    assert service.asked[1][1] == "Bearer key" and json.loads(service.asked[1][2])["query"] == "é"


def test_it_does_not_take_the_key_elsewhere(service: type[Service]) -> None:
    with pytest.raises(OnlineError) as failed:
        fetch("https://service/moved", headers={"Authorization": "Bearer key"})
    assert failed.value.status == 302
    assert [path for path, *_ in service.asked] == ["/moved"]


@pytest.mark.parametrize(
    ("path", "status", "says"),
    [("busy", 429, "error 429"), ("html", None, "unreadable"), ("long", None, "too much")],
)
def test_what_can_go_wrong(
    service: type[Service], path: str, status: int | None, says: str
) -> None:
    with pytest.raises(OnlineError, match=says) as failed:
        fetch(f"https://service/{path}")
    assert failed.value.status == status


def test_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_: Any, **__: Any) -> None:
        raise TimeoutError

    monkeypatch.setattr(OpenerDirector, "open", refuse)
    with pytest.raises(OnlineError, match="Is the PC online"):
        fetch("https://service/a")
    with pytest.raises(ValueError, match="only https"):
        fetch("http://service/a")
