from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from session_rig import Rig, make_rig


@pytest.fixture
async def rig(tmp_path: Path) -> AsyncIterator[Rig]:
    started = await make_rig(tmp_path)
    yield started
    await started.session.close()
