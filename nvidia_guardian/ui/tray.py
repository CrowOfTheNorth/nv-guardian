# SPDX-FileCopyrightText: 2026 NV Guardian contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""System tray icon (moved from ``QtTrayManager`` in the archived ``dev/visual_test.py``).

Changes from the archive:
- Logs via ``logging`` instead of writing into a debug-panel QTextEdit.
- Exposes Qt signals; the controller decides what they do.
- "Check for updates" really checks (helper ``check-update``), replacing
  the archive's item that only replayed the last notification.
- One icon per state (see ``resources.state_icon``).
- Left-click opens the Driver update page when an update is pending (KDE may not
  forward notification clicks), otherwise the Home page.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from nvidia_guardian.constants import APP_NAME
from nvidia_guardian.snapshot import TRAY_BUSY, TRAY_OK, TRAY_UPDATE, TrayState
from nvidia_guardian.ui.resources import state_icon

log = logging.getLogger(__name__)

MENU_CHECK = "Check for updates"
MENU_OPEN = f"Open {APP_NAME}"
MENU_UPDATE = "Install driver update…"
MENU_READINESS = "Game compatibility check"
MENU_SETTINGS = "Settings"
MENU_QUIT = "Quit"


class TrayIcon(QObject):
    check_requested = Signal()
    open_main_requested = Signal()
    open_update_requested = Signal()
    readiness_requested = Signal()
    settings_requested = Signal()
    quit_requested = Signal()

    def __init__(self, parent: QObject | None = None, label: str = "") -> None:
        super().__init__(parent)
        self._label = label  # e.g. "FAKE BACKEND", shown in the tooltip
        self._state = TrayState(TRAY_OK, "Starting…")
        self._tray = QSystemTrayIcon(state_icon(TRAY_OK), self)

        self._menu = QMenu()
        self._status_action: QAction = self._menu.addAction("Starting…")
        self._status_action.setEnabled(False)
        self._menu.addSeparator()
        self.check_action = self._menu.addAction(MENU_CHECK, self.check_requested.emit)
        self.update_action = self._menu.addAction(MENU_UPDATE, self.open_update_requested.emit)
        self.update_action.setVisible(False)
        self._menu.addAction(MENU_OPEN, self.open_main_requested.emit)
        self._menu.addAction(MENU_READINESS, self.readiness_requested.emit)
        self._menu.addAction(MENU_SETTINGS, self.settings_requested.emit)
        self._menu.addSeparator()
        self._menu.addAction(MENU_QUIT, self.quit_requested.emit)
        self._tray.setContextMenu(self._menu)
        self._tray.activated.connect(self._on_activated)
        self._apply()

    @staticmethod
    def is_available() -> bool:
        return QSystemTrayIcon.isSystemTrayAvailable()

    @property
    def state(self) -> TrayState:
        return self._state

    @property
    def has_pending_update(self) -> bool:
        return self._state.kind == TRAY_UPDATE

    def icon_cache_key(self) -> int:
        return self._tray.icon().cacheKey()

    def tooltip(self) -> str:
        return self._tray.toolTip()

    def menu_texts(self) -> list[str]:
        return [a.text() for a in self._menu.actions()
                if not a.isSeparator() and a.isVisible() and a.isEnabled()]

    def show(self) -> None:
        self._tray.show()
        if self._tray.icon().isNull():
            log.warning("tray icon failed to load; the desktop may show a fallback icon")

    def show_message(self, title: str, body: str, timeout_ms: int = 8000) -> None:
        log.info("message: %s: %s", title, body)
        self._tray.showMessage(title, body, state_icon(self._state.kind), timeout_ms)

    def set_state(self, state: TrayState, update_ready: bool = False) -> None:
        """``update_ready``: an update exists (even if skipped) and can be installed."""
        if state.kind != self._state.kind:
            log.info("tray state: %s (%s)", state.kind, state.title)
        self._state = state
        self.update_action.setVisible(update_ready)
        self._apply()

    def _apply(self) -> None:
        busy = self._state.kind == TRAY_BUSY
        self._tray.setIcon(state_icon(self._state.kind))
        self._status_action.setText(self._state.title)
        self.check_action.setEnabled(not busy)
        self.update_action.setEnabled(not busy)
        name = f"{APP_NAME} [{self._label}]" if self._label else APP_NAME
        self._tray.setToolTip(self._state.tooltip(name))

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason not in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            return
        if self.has_pending_update:
            self.open_update_requested.emit()
        else:
            self.open_main_requested.emit()
