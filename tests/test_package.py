"""Smoke test: the package imports and reports a version.

Exists so the gate (ruff, pyright, pytest) has something real to run from the first commit.
"""

import re

import jarvis


def test_package_reports_a_semver_version() -> None:
    assert re.fullmatch(r"\d+\.\d+\.\d+", jarvis.__version__)
