# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Read-only detection of the GPU and the loaded NVIDIA driver.

Adapted from ``DriverChecker.get_installed_info`` in the archived
``daemon/driver_checker.py``:

- The driver version comes from ``/sys/module/nvidia/version`` first (readable
  without root), then ``nvidia-smi``.
- The ``modinfo -F version nvidia`` fallback was dropped: it fails without root
  on Fedora 45 because ``modules.dep`` isn't readable.
- A missing ``nvidia-smi``/``lspci`` binary no longer raises.
- The mock environment variables (``NG_USE_MOCK`` …) were dropped; the
  ``--fake-backend`` fixtures planned for Phase 2 replace them.

Phase 2 adds ``nv-guardian-cli status --json`` as the preferred source.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path

from nv_guardian.models import DriverVersionInfo
from nv_guardian.versions import is_known_version

SYS_MODULE_VERSION = Path("/sys/module/nvidia/version")
SYS_MODULE_NOUVEAU = Path("/sys/module/nouveau")
UNKNOWN_VERSION = "unknown"
UNKNOWN_GPU = "Unknown NVIDIA GPU"

Runner = Callable[[list[str]], str]


def run_command(args: list[str], timeout: float = 10.0) -> str:
    """Run a read-only command; return stripped stdout, or "" on any failure."""
    try:
        result = subprocess.run(args, capture_output=True, text=True, check=False, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return ""
    if result.returncode != 0:
        return ""
    return result.stdout.strip()


def read_loaded_driver_version(path: Path | None = None) -> str | None:
    """Version of the loaded ``nvidia`` kernel module, or None if not loaded."""
    path = path or SYS_MODULE_VERSION  # looked up at call time (tests point it elsewhere)
    try:
        version = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return version if is_known_version(version) else None


def query_nvidia_smi(runner: Runner = run_command) -> list[tuple[str, str]]:
    """(name, driver_version) for each GPU nvidia-smi reports."""
    out = runner(["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"])
    gpus: list[tuple[str, str]] = []
    for line in out.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 2 and parts[0]:
            gpus.append((parts[0], parts[1]))
    return gpus


def gpu_model_from_lspci(runner: Runner = run_command) -> str | None:
    """First NVIDIA display controller from ``lspci``, or None."""
    for line in runner(["lspci"]).splitlines():
        if "NVIDIA" in line and ("VGA" in line or "3D" in line):
            return line.split(":", maxsplit=2)[-1].strip()
    return None


def detect(
    runner: Runner = run_command,
    sys_version_path: Path | None = None,
) -> DriverVersionInfo:
    """Detect the GPU model and loaded driver version (read-only, no root)."""
    gpus = query_nvidia_smi(runner)

    version = read_loaded_driver_version(sys_version_path)
    if version is None and gpus and is_known_version(gpus[0][1]):
        version = gpus[0][1]

    model = gpus[0][0] if gpus else gpu_model_from_lspci(runner)

    return DriverVersionInfo(
        gpu_model=model or UNKNOWN_GPU,
        installed_version=version or UNKNOWN_VERSION,
        basic_driver=version is None and SYS_MODULE_NOUVEAU.is_dir(),
    )
