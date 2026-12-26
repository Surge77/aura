"""Puts the parts together, if the user has connected their Chrome."""

from __future__ import annotations

from jarvis.audit import AuditLog
from jarvis.browser.chrome import Chrome
from jarvis.browser.errand import Errands
from jarvis.browser.setup import default_folder, ready
from jarvis.browser.steps import RULES, TOOLS
from jarvis.browser.thinker import thinker
from jarvis.platform.chrome import open_if_closed
from jarvis.second_look import SecondLook


def errands_in_chrome(log: AuditLog, key: str, look: SecondLook | None) -> Errands | None:
    folder = default_folder()
    token = ready(folder)
    if token is None:
        return None
    return Errands(
        Chrome(folder, token, open_if_closed),
        thinker(key, RULES, TOOLS),
        note=lambda step: log.append("in the browser", durable=True, step=step),
        second_look=look,
    )
