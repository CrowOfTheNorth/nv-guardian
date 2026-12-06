# SPDX-FileCopyrightText: 2026 NV Guardian contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import gc
import os
import shutil
import time
from pathlib import Path

import pytest

# Qt tests run without a display.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# The fake helper pauses between lines for humans; tests don't need that.
os.environ["NG_FAKE_DELAY"] = "0"

FIXTURES = Path(__file__).resolve().parent / "fixtures"
SCENARIOS = sorted(p.name for p in FIXTURES.iterdir() if p.is_dir())


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app
    # Tear Qt objects down while the QApplication still exists, in a known
    # order. Leaving it to interpreter shutdown can abort with heap corruption
    # (PySide destroys wrappers and the app in arbitrary order).
    from nvidia_guardian.ui.resources import clear_cache

    clear_cache()
    app.closeAllWindows()
    for _ in range(3):
        gc.collect()
        app.processEvents()


@pytest.fixture
def scenario(tmp_path):
    """Copy a fixture scenario to a temp dir (tests may modify it)."""

    def make(name: str) -> Path:
        dest = tmp_path / name
        shutil.copytree(FIXTURES / name, dest)
        return dest

    return make


def wait_until(app, condition, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if condition():
            return True
        time.sleep(0.01)
    app.processEvents()
    return condition()
