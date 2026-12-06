# SPDX-FileCopyrightText: 2026 NV Guardian contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""``python3 -m nvidia_guardian`` works without PYTHONPATH."""

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _run(*args):
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    return subprocess.run(
        [sys.executable, "-m", "nvidia_guardian", *args],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=60,
    )


def test_version():
    from nvidia_guardian import __version__

    result = _run("--version")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == f"nvidia-guardian {__version__}"


def test_detect_prints_json():
    result = _run("--detect")
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert set(data) == {"gpu_model", "installed_version"}
