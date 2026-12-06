"""Data contracts (carried over from the archived ``shared/models.py``).

Phase 2 extends these with models for ``available.json``, ``status --json``
and ``check --json``.
"""

from dataclasses import dataclass

from nvidia_guardian.constants import DRIVER_SOURCE


@dataclass
class DriverVersionInfo:
    gpu_model: str
    installed_version: str


@dataclass
class UpdateAvailableEvent:
    gpu_model: str
    installed_version: str
    latest_version: str
    source: str = DRIVER_SOURCE
    timestamp: str = ""


@dataclass
class StateChangedEvent:
    state: str
    message: str
    progress_percent: int = 0
