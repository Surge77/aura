"""The session's tunable numbers."""

from __future__ import annotations

from dataclasses import dataclass

from jarvis.session.dispatch import TOOL_TIMEOUT_S
from jarvis.session.quota import FREE_TIER_TOKENS_PER_MINUTE


@dataclass(frozen=True)
class SessionSettings:
    duck_hold_s: float = 1.5  # a backstop: the detector confirms or dismisses within ~0.6 s
    quota_per_minute: int = FREE_TIER_TOKENS_PER_MINUTE
    pressure_fraction: float = 0.8  # ADR-0017: above this, compress harder
    pressure_trigger_tokens: int = 12_000
    knows_voice: bool = False  # only the user's voice gets this far (ADR-0045)
    tool_timeout_s: float = TOOL_TIMEOUT_S
