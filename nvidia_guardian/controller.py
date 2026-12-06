"""Coordinates tray, notifications and update window.

Adapted from the archived ``agent/controller.py``. The ``DaemonClient`` (an
in-process shim around a stub daemon) was removed. Nothing publishes
``UpdateAvailableEvent`` yet; Phase 2 adds the ``available.json`` watcher
that does.
"""

from __future__ import annotations

import logging
from typing import Protocol

from nvidia_guardian.constants import (
    STATE_IDLE,
    STATE_UPDATE_AVAILABLE,
    TOPIC_STATE_CHANGED,
    TOPIC_UPDATE_AVAILABLE,
)
from nvidia_guardian.events import LocalEventBus, event_bus
from nvidia_guardian.models import StateChangedEvent, UpdateAvailableEvent
from nvidia_guardian.state import StateStore

log = logging.getLogger(__name__)


class Tray(Protocol):
    def show_idle(self) -> None: ...
    def show_update_available(self) -> None: ...


class Notifications(Protocol):
    def show_update_available(self, current, latest, on_update_now, on_later) -> None: ...


class UpdateWindowLike(Protocol):
    def open(self, gpu_model: str, installed_version: str, latest_version: str) -> None: ...


class AppController:
    def __init__(
        self,
        tray: Tray,
        notifications: Notifications,
        update_window: UpdateWindowLike,
        bus: LocalEventBus = event_bus,
        state: StateStore | None = None,
    ) -> None:
        self._tray = tray
        self._notifications = notifications
        self._update_window = update_window
        self._bus = bus
        self.state = state or StateStore()
        self.pending_update: UpdateAvailableEvent | None = None

    def start(self) -> None:
        self._bus.subscribe(TOPIC_UPDATE_AVAILABLE, self.on_update_available)
        self._bus.subscribe(TOPIC_STATE_CHANGED, self.on_state_changed)
        self._tray.show_idle()
        log.info("controller started")

    def stop(self) -> None:
        self._bus.unsubscribe(TOPIC_UPDATE_AVAILABLE, self.on_update_available)
        self._bus.unsubscribe(TOPIC_STATE_CHANGED, self.on_state_changed)

    def on_update_available(self, event: UpdateAvailableEvent) -> None:
        """Show the tray state and a notification for a newer driver."""
        self.pending_update = event
        self.state.set_state(STATE_UPDATE_AVAILABLE, f"{event.latest_version} available")
        self._tray.show_update_available()
        self._notifications.show_update_available(
            current=event.installed_version,
            latest=event.latest_version,
            on_update_now=lambda: self.open_update_window(event),
            on_later=self.dismiss_update,
        )

    def open_update_window(self, event: UpdateAvailableEvent | None = None) -> bool:
        """Open the update window for ``event`` (default: the pending update)."""
        event = event or self.pending_update
        if event is None:
            return False
        self._update_window.open(
            gpu_model=event.gpu_model,
            installed_version=event.installed_version,
            latest_version=event.latest_version,
        )
        return True

    def dismiss_update(self) -> None:
        """'Later': back to idle. Snooze/skip persistence arrives in Phase 2."""
        self.pending_update = None
        self.state.set_state(STATE_IDLE, "Update dismissed")
        self._tray.show_idle()

    def on_state_changed(self, event: StateChangedEvent) -> None:
        self.state.set_state(event.state, event.message, event.progress_percent)
        log.info("state changed: %s", event)
