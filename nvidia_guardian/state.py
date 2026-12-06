# SPDX-FileCopyrightText: 2026 NV Guardian contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""In-memory app state (carried over from the archived ``daemon/state.py``).

Per the rebuild plan, real state is derived from ``signed-nvidia`` output on
every refresh; this store only holds the last derived values for the UI.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from nvidia_guardian.snapshot import TRAY_OK, Snapshot, TrayState


@dataclass
class AppState:
    tray: TrayState = field(default_factory=lambda: TrayState(TRAY_OK, "Starting…"))
    snapshot: Snapshot | None = None


class StateStore:
    def __init__(self) -> None:
        self._state = AppState()

    @property
    def state(self) -> AppState:
        return self._state

    def set(self, tray: TrayState, snapshot: Snapshot | None) -> None:
        self._state = AppState(tray=tray, snapshot=snapshot)
