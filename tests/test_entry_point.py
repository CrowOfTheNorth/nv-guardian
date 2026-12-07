# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""``python3 -m nv_guardian`` works without PYTHONPATH."""

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _run(*args):
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    return subprocess.run(
        [sys.executable, "-m", "nv_guardian", *args],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=60,
    )


def test_version():
    from nv_guardian import __version__

    result = _run("--version")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == f"nv-guardian {__version__}"


def test_detect_prints_json(fake_machine, capsys):
    """In-process, so it reads the fake machine (conftest), never this one."""
    from nv_guardian.app import main
    from nv_guardian.driver_info import UNKNOWN_GPU

    (fake_machine / "sys-module-nvidia-version").write_text("620.85.02\n")
    assert main(["--detect"]) == 0
    data = json.loads(capsys.readouterr().out)
    # No lspci or nvidia-smi on the (empty) PATH; the version comes from the fake /sys.
    assert data == {"gpu_model": UNKNOWN_GPU, "installed_version": "620.85.02",
                    "basic_driver": False}
