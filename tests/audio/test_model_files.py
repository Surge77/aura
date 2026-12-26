from __future__ import annotations

import hashlib
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from jarvis.audio.model_files import File, ModelFilesError, Models, default_folder, fetch, missing

GOOD = b"a network" * 1000


def models(source: str) -> Models:
    good = File("one.onnx", len(GOOD), hashlib.sha256(GOOD).hexdigest())
    return Models(source, "free", (good,))


NOBODY = models("https://nobody.invalid/")


class Server(BaseHTTPRequestHandler):
    """Ends every answer after `at_most` bytes, as a bad connection does."""

    body = GOOD
    at_most = 10**9
    asked: list[str | None]

    def do_GET(self) -> None:
        wanted = self.headers.get("Range")
        type(self).asked.append(wanted)
        start = int(wanted.removeprefix("bytes=").removesuffix("-")) if wanted else 0
        rest = self.body[start:]
        self.send_response(206 if wanted else 200)
        self.send_header("Content-Length", str(len(rest)))
        self.end_headers()
        self.wfile.write(rest[: self.at_most])

    def log_message(self, format: str, *args: object) -> None: ...


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    monkeypatch.setattr(Server, "asked", [], raising=False)
    http = ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=http.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{http.server_port}/"
    http.shutdown()
    http.server_close()


def test_a_file_is_fetched_once(server: str, tmp_path: Path) -> None:
    told: list[str] = []
    here = tmp_path / "jarvis" / "models"
    assert missing(here, NOBODY) == [*NOBODY.files]
    fetch(here, told.append, models(server))
    fetch(here, told.append, NOBODY)
    assert missing(here, NOBODY) == []
    assert [path.name for path in here.iterdir()] == ["one.onnx"]
    assert len(told) == 1


@pytest.mark.parametrize("other", [GOOD[:-1] + b"!", GOOD + b"!", GOOD[:-1], b""])
def test_any_other_file_is_not_used(
    server: str, tmp_path: Path, other: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Server, "body", other)
    with pytest.raises(ModelFilesError):
        fetch(tmp_path / "m", lambda _: None, models(server))
    assert list((tmp_path / "m").iterdir()) == []


def test_a_file_changed_later_is_missing(server: str, tmp_path: Path) -> None:
    fetch(tmp_path / "m", lambda _: None, models(server))
    (tmp_path / "m" / "one.onnx").write_bytes(b"x" * len(GOOD))
    assert missing(tmp_path / "m", NOBODY) == [*NOBODY.files]


def test_a_bad_connection_goes_on_where_it_stopped(
    server: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Server, "at_most", 4000)
    fetch(tmp_path / "m", lambda _: None, models(server))
    assert missing(tmp_path / "m", NOBODY) == []
    assert Server.asked == [None, "bytes=4000-", "bytes=8000-"]


def test_no_connection_is_said(
    server: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Server, "at_most", 0)
    with pytest.raises(ModelFilesError, match=r"Could not fetch one\.onnx"):
        fetch(tmp_path / "m", lambda _: None, models(server))
    assert len(Server.asked) == 1


def test_a_folder_that_cannot_be_made_is_said(tmp_path: Path) -> None:
    (tmp_path / "file").write_text("in the way")
    with pytest.raises(ModelFilesError, match="Could not fetch"):
        fetch(tmp_path / "file" / "m", lambda _: None, NOBODY)


def test_they_are_kept_with_the_log() -> None:
    folder = default_folder({"LOCALAPPDATA": "C:/Local"})
    assert folder == Path("C:/Local/jarvis/models")


def test_a_file_can_come_from_elsewhere(server: str, tmp_path: Path) -> None:
    (good,) = NOBODY.files
    elsewhere = File(good.name, good.size, good.sha256, server)
    fetch(tmp_path, lambda _: None, Models(NOBODY.source, "free", (elsewhere,)))
    assert (tmp_path / good.name).read_bytes() == GOOD
