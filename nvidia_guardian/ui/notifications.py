"""Update notifications.

``NotificationManager`` is the archived ``agent/notifications.py`` (callback
holder). ``TrayNotificationManager`` replaces ``QtNotificationManager`` from
the archived ``dev/visual_test.py`` and actually shows the popup through the
tray, which the archive did inside the tray class.

Phase 2 replaces the plain popup with Update now / Remind me later / Skip.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

log = logging.getLogger(__name__)


@dataclass
class NotificationActions:
    on_update_now: Callable[[], None]
    on_later: Callable[[], None]


class NotificationManager:
    def __init__(self) -> None:
        self._last_actions: NotificationActions | None = None

    def show_update_available(
        self,
        current: str,
        latest: str,
        on_update_now: Callable[[], None],
        on_later: Callable[[], None],
    ) -> None:
        self._last_actions = NotificationActions(on_update_now=on_update_now, on_later=on_later)
        self._present(
            "NVIDIA driver update available",
            f"NVIDIA {latest} is available (you have {current}). "
            "Click here or on the tray icon to see details.",
        )

    def _present(self, title: str, body: str) -> None:
        log.info("notification: %s: %s", title, body)

    def trigger_update_now(self) -> None:
        if self._last_actions is not None:
            self._last_actions.on_update_now()

    def trigger_later(self) -> None:
        if self._last_actions is not None:
            self._last_actions.on_later()


class TrayNotificationManager(NotificationManager):
    """Shows notifications as tray popups (org.freedesktop.Notifications on Plasma)."""

    def __init__(self, tray) -> None:
        super().__init__()
        self._tray = tray

    def _present(self, title: str, body: str) -> None:
        super()._present(title, body)
        self._tray.show_message(title, body)
