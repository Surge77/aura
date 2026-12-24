"""Redaction must catch the secrets a developer's files actually contain, and leave code alone.

Fake keys below are built from pieces so secret scanners do not flag this file.
"""

import pytest

from jarvis.redact import REDACTED, redact

GOOGLE = "AIza" + "Sy" + "A" * 33
GITHUB = "ghp_" + "b" * 36
AWS = "AKIA" + "ABCDEFGHIJKLMNOP"
OPENAI = "sk-proj-" + "c" * 40
ANTHROPIC = "sk-ant-" + "d" * 40
JWT = "eyJ" + "a" * 20 + "." + "b" * 20 + "." + "c" * 20


@pytest.mark.parametrize("secret", [GOOGLE, GITHUB, AWS, OPENAI, ANTHROPIC, JWT])
def test_known_key_shapes_are_redacted(secret: str) -> None:
    result = redact(f"config = {{'key': '{secret}'}}")
    assert secret not in result.text
    assert REDACTED in result.text
    assert result.found


def test_private_key_block_is_redacted_whole() -> None:
    block = "-----BEGIN RSA PRIVATE KEY-----\nMIIEow\nabc\n-----END RSA PRIVATE KEY-----"
    result = redact(f"before\n{block}\nafter")
    assert result.text == f"before\n{REDACTED}\n\n\n\nafter"  # the lines after it keep their number


@pytest.mark.parametrize(
    "line",
    ["DB_PASSWORD=hunter2hunter2", "api_key: 'abcdefgh12345'", "client.secret = s3cr3tvalue"],
)
def test_secret_named_assignments_keep_the_name_and_drop_the_value(line: str) -> None:
    result = redact(line)
    name = line.split("=")[0].split(":")[0]
    assert result.text.startswith(name.rstrip())
    assert REDACTED in result.text
    assert line.split("=")[-1].split(":")[-1].strip(" '") not in result.text


def test_found_names_the_pattern_not_the_secret() -> None:
    result = redact(GOOGLE)
    assert result.found == ("google api key",)
    assert GOOGLE not in "".join(result.found)


@pytest.mark.parametrize(
    "code",
    [
        "def get_token(user):\n    return user.token\n",
        "password_field = forms.CharField()\n",
        "MAX_TOKENS = 4096\n",
        "skeleton = 'sk-'  # prefix only\n",
    ],
)
def test_ordinary_code_is_untouched(code: str) -> None:
    result = redact(code)
    assert result.text == code
    assert result.found == ()


@pytest.mark.parametrize(
    "line",
    [
        '  "password": "hunter2hunter2",',
        "export API_KEY=abcd1234efgh5678",
        "client_secret: 'zyxwvutsrq987654'  # from the console",
    ],
)
def test_json_export_and_commented_assignments_are_redacted(line: str) -> None:
    result = redact(line)
    assert REDACTED in result.text
    for secret in ("hunter2hunter2", "abcd1234efgh5678", "zyxwvutsrq987654"):
        assert secret not in result.text


@pytest.mark.parametrize(
    ("text", "secret"),
    [
        ('{"password":"hunter2hunter2"}', "hunter2hunter2"),
        ('{"user":"bob","api_key":"abcd1234efgh"}', "abcd1234efgh"),
        ("export DB_PASSWORD='correct horse battery staple'", "correct horse battery staple"),
        ("url = https://deploy:pa55w0rd-xyz@git.example.com/repo.git", "pa55w0rd-xyz"),
    ],
)
def test_compact_json_spaced_values_and_url_credentials(text: str, secret: str) -> None:
    result = redact(text)
    assert secret not in result.text
    assert REDACTED in result.text


@pytest.mark.parametrize("end", ["\r\n", "\r", "\f", "\x85", "\u2028"])
def test_lines_of_other_systems_are_lines(end: str) -> None:
    """Most files on Windows end their lines in two characters, and these leaked until 12-24."""
    lines = ["debug: true", "password: tulip-harbour-93", "API_KEY=tulip-harbour-93", "port: 1"]
    said = redact(end.join(lines) + end).text
    assert "tulip" not in said
    assert said.replace(REDACTED, "tulip-harbour-93") == end.join(lines) + end


def test_a_mark_at_the_start_of_the_file_hides_nothing() -> None:
    assert redact("\ufeffapi_key=abcd0123456789").text == f"\ufeffapi_key={REDACTED}"


def test_url_without_credentials_is_untouched() -> None:
    text = "see https://example.com:8080/path and git@github.com:Surge77/jarvis.git"
    assert redact(text).text == text


def test_unterminated_private_key_block_is_redacted_to_the_end() -> None:
    result = redact("cert ok\n-----BEGIN PRIVATE KEY-----\nMIIEvgIBADANBgkqhkiG9w0B")
    assert result.text == f"cert ok\n{REDACTED}\n"  # as many lines as before


def test_adversarial_input_stays_fast() -> None:
    import time

    start = time.perf_counter()
    redact("password" * 8_000)
    redact("a=" + "token" * 12_000)
    redact("eyJ-" * 100_000)
    assert time.perf_counter() - start < 1.0
