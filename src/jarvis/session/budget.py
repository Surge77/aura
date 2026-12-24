"""Whether the free tier can cover another turn, and what to do when it cannot (ADR-0017)."""

from __future__ import annotations

import logging
import math
from collections.abc import Callable

from jarvis.session.link import Link
from jarvis.session.ports import Observer
from jarvis.session.quota import QuotaMeter
from jarvis.session.settings import SessionSettings
from jarvis.voice.base import Usage

log = logging.getLogger(__name__)


class Budget:
    def __init__(
        self,
        link: Link,
        observer: Observer,
        settings: SessionSettings,
        clock: Callable[[], float],
    ) -> None:
        self.meter = QuotaMeter(settings.quota_per_minute, clock=clock)
        self.refused = False  # the last turn was turned down: send none of it
        self._link = link
        self._observer = observer
        self._settings = settings
        self._last_prompt_tokens = 0
        self._pressure_applied = False

    def admit(self) -> bool:
        """Can the per-minute quota cover another turn? If not, tell the user."""
        wait = self.meter.seconds_until_affordable(self._last_prompt_tokens)
        self.refused = wait > 0
        if math.isinf(wait):  # waiting cannot help: the history alone is over the limit
            self._observer.on_notice(
                "This conversation outgrew the free-tier limit. Starting a new one; ask again."
            )
            self._link.recycle("outgrown", fresh=True)
            self._link.ensure_ready()
        elif self.refused:
            self._observer.on_notice(
                f"Free-tier limit reached; ready again in {math.ceil(wait)} s."
            )
        return not self.refused

    def record(self, usage: Usage) -> None:
        self.meter.record(usage.total)
        self._last_prompt_tokens = usage.prompt_tokens
        if not self._pressure_applied and self.meter.fraction() >= self._settings.pressure_fraction:
            self._pressure_applied = True
            log.warning("quota at %.0f%%; compressing harder", self.meter.fraction() * 100)
            self._link.set_compression_trigger(self._settings.pressure_trigger_tokens)
            self._link.recycle("compression")  # applies from the next connection

    def new_conversation(self) -> None:
        self._last_prompt_tokens = 0  # it has no history to bill
