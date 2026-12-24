"""The gate is the defence against injected requests, so its edges are tested hardest."""

import os
from pathlib import Path, PurePosixPath

import pytest

from jarvis.policy import Decision, PathDeniedError, Policy, is_sensitive
from jarvis.tools.base import Capability
from jarvis.tools.fs import ListDir, ReadFile


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    (root / "src").mkdir(parents=True)
    (root / "src" / "app.py").write_text("print('hi')\n")
    (root / ".env").write_text("GEMINI_API_KEY=abc\n")
    (tmp_path / "outside.txt").write_text("not yours\n")
    return root


@pytest.mark.parametrize(
    ("capability", "expected"),
    [
        (Capability.READ, Decision.ALLOW),
        (Capability.EXECUTE, Decision.ASK),
        (Capability.WRITE, Decision.ASK),
        (Capability.NETWORK, Decision.ASK),
    ],
)
def test_class_decisions(project: Path, capability: Capability, expected: Decision) -> None:
    assert Policy(project).decide(capability) is expected


def test_control_is_free_until_untrusted_data_was_read(project: Path) -> None:
    assert Policy(project).decide(Capability.CONTROL) is Decision.ALLOW
    assert Policy(project).decide(Capability.CONTROL, tainted=True) is Decision.ASK


def test_resolves_a_normal_project_file(project: Path) -> None:
    assert Policy(project).resolve("src/app.py") == (project / "src" / "app.py").resolve()


@pytest.mark.parametrize("path", ["../outside.txt", "src/../../outside.txt", "/etc/passwd"])
def test_paths_outside_the_project_are_denied(project: Path, path: str) -> None:
    with pytest.raises(PathDeniedError, match="outside"):
        Policy(project).resolve(path)


def test_absolute_path_inside_is_fine_but_outside_is_not(project: Path, tmp_path: Path) -> None:
    policy = Policy(project)
    assert policy.resolve(str(project / "src" / "app.py")).name == "app.py"
    with pytest.raises(PathDeniedError):
        policy.resolve(str(tmp_path / "outside.txt"))


@pytest.mark.parametrize("path", [".env", "./.env", "src/../.env", ".ENV", "config/.env.local"])
def test_env_files_are_denied_however_they_are_spelled(project: Path, path: str) -> None:
    with pytest.raises(PathDeniedError, match="secrets"):
        Policy(project).resolve(path)


def test_symlink_escaping_the_project_is_denied(project: Path, tmp_path: Path) -> None:
    link = project / "escape"
    try:
        link.symlink_to(tmp_path / "outside.txt")
    except OSError:
        pytest.skip("creating symlinks needs Developer Mode or admin on Windows")
    with pytest.raises(PathDeniedError, match="outside"):
        Policy(project).resolve("escape")


@pytest.fixture
def looked_at(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """What Windows is asked about. A name on another computer is enough to log in there."""
    paths, really = list[str](), os.path.realpath

    def realpath(path: str, **kw: bool) -> str:
        paths.append(str(path))
        return str(path) if "server" in str(path) else really(path, **kw)

    monkeypatch.setattr(os.path, "realpath", realpath)
    return paths


@pytest.mark.parametrize(
    "path",
    [
        "\\\\server\\share\\x.py",
        "//server/share/x.py",
        "\\\\?\\UNC\\server\\share\\x.py",
        "\\\\.\\pipe\\server",
        "Q:/server/x.py",
    ],
)
def test_another_computer_is_refused_without_asking_it(
    project: Path, looked_at: list[str], path: str
) -> None:
    with pytest.raises(PathDeniedError, match="outside"):
        Policy(project).resolve(path)
    assert not [asked for asked in looked_at if "server" in asked]


@pytest.mark.parametrize(
    ("links", "denied"),
    [
        ({"src": "\\\\?\\UNC\\server\\share"}, True),
        ({"src": "other", "other": "\\\\server\\share"}, True),
        ({"src": "src"}, True),
        ({"src": "other"}, False),
    ],
)
async def test_a_link_to_another_computer_is_not_followed(
    project: Path,
    looked_at: list[str],
    monkeypatch: pytest.MonkeyPatch,
    links: dict[str, str],
    denied: bool,
) -> None:
    """Made up, because Windows lets only some accounts create a link."""

    def islink(path: Path | str) -> bool:
        return Path(path).name in links

    def readlink(path: Path | str) -> str:
        return links[Path(path).name]

    monkeypatch.setattr(os.path, "islink", islink)
    monkeypatch.setattr(os, "readlink", readlink)
    if denied:
        with pytest.raises(PathDeniedError, match="outside"):
            Policy(project).resolve("src/app.py")
        listed = await ListDir(Policy(project)).run({"path": "."})
        assert "src" not in listed.output
    else:
        assert Policy(project).resolve("src/app.py").name == "app.py"
    assert not [asked for asked in looked_at if "server" in asked]


@pytest.mark.parametrize(
    "path",
    [
        "keys/server.pem",
        "deploy/prod.key",
        "home/.ssh/config",
        ".aws/credentials",
        "id_rsa",
        "id_ed25519.pub",
        ".git/config",
        "secrets.yaml",
        "credentials.json",
        ".npmrc",
    ],
)
def test_sensitive_paths(path: str) -> None:
    assert is_sensitive(PurePosixPath(path))


@pytest.mark.parametrize(
    "path", ["src/app.py", "README.md", ".git/HEAD", "docs/environment.md", "keyboard.py"]
)
def test_ordinary_paths_are_not_sensitive(path: str) -> None:
    assert not is_sensitive(PurePosixPath(path))


@pytest.mark.parametrize(
    "path",
    [
        ".env:$DATA",  # alternate data stream syntax
        ".env::$DATA",
        "src/app.py:hidden",  # a hidden stream on an ordinary file
        ".env ",  # Windows drops trailing spaces...
        ".env.",  # ...and trailing dots, so these name .env itself
        ".env...",
        "ENV~1",  # 8.3 short name (resolves to .env when short names are enabled)
    ],
)
def test_windows_path_tricks_never_reach_a_secret(project: Path, path: str) -> None:
    policy = Policy(project)
    try:
        resolved = policy.resolve(path)
    except PathDeniedError:
        return
    # If a trick resolves at all, it must not be the .env file under another name.
    assert resolved.name.lower() != ".env"
    assert ":" not in resolved.name


def test_unresolvable_paths_are_denied_not_raised(project: Path) -> None:
    with pytest.raises(PathDeniedError):
        Policy(project).resolve("src/a\x00b.py")


def _make_loop(project: Path) -> None:
    loop = project / "loop"
    try:
        loop.symlink_to(loop)
    except OSError:
        pytest.skip("creating symlinks needs Developer Mode or admin on Windows")


def test_symlink_loop_neither_crashes_nor_escapes(project: Path) -> None:
    # POSIX raises on a loop (turned into PathDeniedError); Windows resolves it to a path inside
    # the project. Either is safe: what must never happen is an exception or an escape.
    _make_loop(project)
    try:
        resolved = Policy(project).resolve("loop/x.py")
    except PathDeniedError:
        return
    assert resolved.is_relative_to(project.resolve())


async def test_reading_through_a_symlink_loop_returns_an_error(project: Path) -> None:
    _make_loop(project)
    result = await ReadFile(Policy(project)).run({"path": "loop/x.py"})
    assert result.error


@pytest.mark.parametrize("path", ["vendor/repo/.git/config", "a/b/c/.git/config"])
def test_nested_repository_config_is_sensitive(path: str) -> None:
    assert is_sensitive(PurePosixPath(path))


def test_nested_git_metadata_other_than_config_is_readable() -> None:
    assert not is_sensitive(PurePosixPath("vendor/repo/.git/HEAD"))


def test_nothing_is_created_under_a_root_inside_git(tmp_path: Path) -> None:
    root = tmp_path / ".git" / "hooks"
    root.mkdir(parents=True)
    with pytest.raises(PathDeniedError, match=r"inside \.git"):
        Policy(root).resolve_new("pre-commit")
