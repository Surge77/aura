from __future__ import annotations

import os

import pytest

# No windows on the desktop of whoever runs the tests. Has to be set before Qt starts.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="session")
def qt() -> object:
    """One for all tests: Qt allows no second one."""
    widgets = pytest.importorskip("PySide6.QtWidgets")
    return widgets.QApplication.instance() or widgets.QApplication(["test"])
