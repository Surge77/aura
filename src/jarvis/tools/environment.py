"""What the programs Jarvis starts get to see of its environment."""

from __future__ import annotations

import re
from collections.abc import Mapping

_PRIVATE = re.compile(r"key|token|secret|password|credential", re.IGNORECASE)
# For git, and for programs that use it: a "partial" repository names a program to fetch missing
# objects with, and git would run it even for `git status`. The second one is for older versions.
NO_FETCHING = {"GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "none"}
_NOT_PASSED_ON = {"VIRTUAL_ENV", "PYTHONHOME", "PYTHONPATH"}  # Jarvis's, not the project's


def for_others(ours: Mapping[str, str]) -> dict[str, str]:
    """Without Jarvis's own Python, and without anything that sounds like a secret."""
    kept = {
        name: value
        for name, value in ours.items()
        if name.upper() not in _NOT_PASSED_ON and not _PRIVATE.search(name)
    }
    # CI: test runners that would wait for changes run once instead.
    return kept | {"CI": "1", "NO_COLOR": "1", "PYTHONIOENCODING": "utf-8"}
