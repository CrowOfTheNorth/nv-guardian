"""Event bus, state store and controller wiring (no Qt)."""

from nvidia_guardian.constants import (
    DRIVER_SOURCE,
    STATE_IDLE,
    STATE_UPDATE_AVAILABLE,
    TOPIC_UPDATE_AVAILABLE,
)
from nvidia_guardian.controller import AppController
from nvidia_guardian.events import LocalEventBus
from nvidia_guardian.models import UpdateAvailableEvent
from nvidia_guardian.state import StateStore
from nvidia_guardian.ui.notifications import NotificationManager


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
    assert store.state.state == STATE_IDLE
    store.set_state("BUSY", "working", 40)
    assert (store.state.state, store.state.message, store.state.progress_percent) == ("BUSY", "working", 40)


def test_update_event_source_is_ublue():
    event = UpdateAvailableEvent("GPU", "1.0", "1.1")
    assert event.source == DRIVER_SOURCE == "ublue-akmods-nvidia-open"


class FakeTray:
    def __init__(self):
        self.calls = []

    def show_idle(self):
        self.calls.append("idle")

    def show_update_available(self):
        self.calls.append("update")


class FakeWindow:
    def __init__(self):
        self.opened = []

    def open(self, gpu_model, installed_version, latest_version):
        self.opened.append((gpu_model, installed_version, latest_version))


def _controller():
    bus = LocalEventBus()
    tray, notes, window = FakeTray(), NotificationManager(), FakeWindow()
    return AppController(tray, notes, window, bus=bus), bus, tray, notes, window


def test_controller_update_flow():
    controller, bus, tray, notes, window = _controller()
    controller.start()
    bus.publish(TOPIC_UPDATE_AVAILABLE, UpdateAvailableEvent("RTX", "620.85.02", "620.85.03"))

    assert tray.calls == ["idle", "update"]
    assert controller.state.state.state == STATE_UPDATE_AVAILABLE
    assert window.opened == []

    notes.trigger_update_now()
    assert window.opened == [("RTX", "620.85.02", "620.85.03")]


def test_controller_later_returns_to_idle():
    controller, bus, tray, notes, window = _controller()
    controller.start()
    bus.publish(TOPIC_UPDATE_AVAILABLE, UpdateAvailableEvent("RTX", "620.85.02", "620.85.03"))
    notes.trigger_later()
    assert controller.pending_update is None
    assert controller.state.state.state == STATE_IDLE
    assert tray.calls[-1] == "idle"
    assert controller.open_update_window() is False
    assert window.opened == []


def test_controller_start_twice_delivers_once():
    controller, bus, tray, notes, window = _controller()
    controller.start()
    controller.start()
    bus.publish(TOPIC_UPDATE_AVAILABLE, UpdateAvailableEvent("RTX", "1.0", "1.1"))
    assert tray.calls.count("update") == 1
