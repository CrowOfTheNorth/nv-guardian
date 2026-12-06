# SPDX-FileCopyrightText: 2026 NV Guardian contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Event bus and state store (no Qt)."""

from nvidia_guardian.constants import DRIVER_SOURCE
from nvidia_guardian.events import LocalEventBus
from nvidia_guardian.snapshot import TRAY_OK, TRAY_UPDATE, Snapshot, TrayState
from nvidia_guardian.state import StateStore


def test_event_bus_publish_and_unsubscribe():
    bus = LocalEventBus()
    seen = []
    bus.subscribe("t", seen.append)
    bus.publish("t", 1)
    bus.unsubscribe("t", seen.append)
    bus.publish("t", 2)
    assert seen == [1]


def test_event_bus_duplicate_subscribe_is_noop():
    bus = LocalEventBus()
    seen = []
    bus.subscribe("t", seen.append)
    bus.subscribe("t", seen.append)
    bus.publish("t", "x")
    assert seen == ["x"]


def test_state_store():
    store = StateStore()
    assert store.state.tray.kind == TRAY_OK and store.state.snapshot is None
    snap = Snapshot()
    store.set(TrayState(TRAY_UPDATE, "x"), snap)
    assert store.state.tray.kind == TRAY_UPDATE and store.state.snapshot is snap


def test_driver_source_is_ublue():
    assert DRIVER_SOURCE == "ublue-akmods-nvidia-open"
