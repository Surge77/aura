"""The policy gate: deterministic code, outside the model, decides what runs.

Adapted from regin `src/regin/permissions.py` @ a06160a (ADR-0008): the allow / ask / deny
decision with deny as the default. Jarvis decides by capability class instead of per-tool rules
(ADR-0005), confines file access to one project root, and denies sensitive paths no matter who
asks (THREAT_MODEL: injected READ requests).
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from enum import StrEnum
from fnmatch import translate
from pathlib import Path, PurePosixPath

from jarvis.tools.base import Capability


class Decision(StrEnum):
    ALLOW = "allow"
    ASK = "ask"  # a physical confirmation decides (jarvis.confirm)
    DENY = "deny"


# Matched against each path component and against the path relative to the project root.
SENSITIVE_PATTERNS: tuple[str, ...] = (
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "id_rsa*",
    "id_ed25519*",
    "id_ecdsa*",
    ".ssh",
    ".aws",
    ".gnupg",
    ".netrc",
    ".npmrc",
    ".pypirc",
    ".git-credentials",
    "credentials*",
    "secrets*",
    "*.keystore",
    ".git/config",
)


_CLASS_DECISIONS: dict[Capability, Decision] = {
    Capability.READ: Decision.ALLOW,
    Capability.EXECUTE: Decision.ASK,
    Capability.WRITE: Decision.ASK,
    Capability.SCREEN: Decision.ASK,
    Capability.NETWORK: Decision.ASK,
}


class PathDeniedError(PermissionError):
    """A path is outside the project or matches the sensitive list."""


@dataclass
class Policy:
    project_root: Path  # changes when the user switches projects
    unlimited: bool = False  # also outside the project, and SYSTEM (ADR-0049)

    def decide(self, capability: Capability, *, tainted: bool = False) -> Decision:
        """The class-level decision. File-level checks happen in `resolve`.

        `tainted`: the model has read untrusted data since the user last spoke, so what it asks
        for now may be that data's idea.
        """
        if capability is Capability.NOTES:
            return Decision.DENY if tainted else Decision.ALLOW
        if capability in (Capability.CONTROL, Capability.LOOKUP):
            return Decision.ASK if tainted else Decision.ALLOW
        if capability is Capability.SYSTEM and self.unlimited:
            return Decision.ASK  # which full access does without, but writes down first
        return _CLASS_DECISIONS.get(capability, Decision.DENY)

    def resolve(self, path: str) -> Path:
        """Turn a model-supplied path into a real path inside the project, or refuse. Without
        limits, it may be anywhere on this PC.

        Resolves symlinks and `..` first, so neither can escape the root, then checks every
        component against the sensitive list. Before all that, a path that leads to another
        computer is refused: Windows would log in there only to look.
        """
        try:
            root = self.project_root.resolve()
            asked = Path(os.path.normpath(root / path))
            drive = asked.drive if self.unlimited and asked.drive[1:] == ":" else root.drive
            candidate = None if leaves(asked, drive.lower()) else asked.resolve()
        except (OSError, RuntimeError, ValueError) as exc:  # loops, invalid names
            raise PathDeniedError(f"{path!r} cannot be resolved") from exc
        inside = candidate is not None and candidate.is_relative_to(root)
        if candidate is None or not (inside or self.unlimited):
            raise PathDeniedError(f"{path!r} is outside the project")
        relative = PurePosixPath(candidate.relative_to(root if inside else candidate.anchor))
        for part in relative.parts:
            # ':' names an NTFS alternate data stream; Windows silently drops trailing dots
            # and spaces. Either can make a name look harmless and open something else.
            if ":" in part or part.endswith((".", " ")):
                raise PathDeniedError(f"{path!r} is not a plain file path")
        if is_sensitive(relative):
            raise PathDeniedError(f"{path!r} may hold secrets; Jarvis never touches it")
        return candidate

    def resolve_new(self, path: str) -> Path:
        """The same for a file to be created."""
        candidate = self.resolve(path)
        odd = any(c in '<>"|?*' or not c.isprintable() for c in path)
        if odd or candidate == self.project_root.resolve() or candidate.is_reserved():
            raise PathDeniedError(f"{path!r} is not a file name")
        # As asked for and as resolved, root included: neither a link nor the root may hide it.
        parts = (*candidate.parts, *PurePosixPath(path.replace("\\", "/")).parts)
        if ".git" in (part.lower() for part in parts):  # a hook in there runs by itself
            raise PathDeniedError("Jarvis creates nothing inside .git")
        return candidate


def leaves(path: Path, drive: str, more_links: int = 20) -> bool:
    """Whether this path, or a link on the way, leads to another drive or computer. Finds out
    without following anything: a link is read, not opened."""
    if path.drive.lower() != drive:
        return True
    for part in (*reversed(path.parents), path):
        if os.path.islink(part):  # noqa: PTH114 - no error for names Windows does not allow
            to = os.readlink(part)  # noqa: PTH115 - the text as it is
            if to[5:6] == ":":  # Windows' long way to write a local path: \\?\C:\folder
                to = to.removeprefix("\\\\?\\")
            target = Path(os.path.normpath(part.parent / to / path.relative_to(part)))
            return more_links == 0 or leaves(target, drive, more_links - 1)
    return False


# One expression for all of them, because a search asks this about every file of the project.
_SECRET_NAME = re.compile("|".join(translate(p) for p in SENSITIVE_PATTERNS if "/" not in p))
_SECRET_PATHS = tuple(f"/{p}/" for p in SENSITIVE_PATTERNS if "/" in p)


def is_sensitive(relative: PurePosixPath) -> bool:
    text = relative.as_posix().lower()
    if any(path in f"/{text}/" for path in _SECRET_PATHS):  # the sequence at any depth
        return True
    return any(_SECRET_NAME.match(part) for part in text.split("/"))
