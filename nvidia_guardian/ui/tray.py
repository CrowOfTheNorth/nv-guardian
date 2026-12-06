"""System tray icon (moved from ``QtTrayManager`` in the archived ``dev/visual_test.py``).

Changes from the archive:
- Logs via ``logging`` instead of writing into a debug-panel QTextEdit.
- Exposes Qt signals instead of calling the notification manager directly.
- The fake "Check for Update" item (it only replayed the last notification)
  is gone; Phase 2 adds a "Check for updates now" item that really checks.
- Left-click opens the update window when an update is pending (KDE may not
  forward notification clicks), otherwise the main window.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from nvidia_guardian.constants import APP_NAME
from nvidia_guardian.ui.resources import tray_icon

log = logging.getLogger(__name__)


class TrayIcon(QObject):
    open_main_requested = Signal()
    open_update_requested = Signal()
    quit_requested = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._has_pending_update = False
        self._icon: QIcon = tray_icon()
        self._tray = QSystemTrayIcon(self._icon, self)
        self._tray.setToolTip(APP_NAME)

        self._menu = QMenu()
        self._menu.addAction(f"Open {APP_NAME}", self.open_main_requested.emit)
        self._menu.addSeparator()
        self._menu.addAction("Quit", self.quit_requested.emit)
        self._tray.setContextMenu(self._menu)

        self._tray.messageClicked.connect(self._on_message_clicked)
        self._tray.activated.connect(self._on_activated)

    @staticmethod
    def is_available() -> bool:
        return QSystemTrayIcon.isSystemTrayAvailable()

    @property
    def has_pending_update(self) -> bool:
        return self._has_pending_update

    def menu_texts(self) -> list[str]:
        return [a.text() for a in self._menu.actions() if not a.isSeparator()]

    def show(self) -> None:
        self._tray.show()
        if self._tray.icon().isNull():
            log.warning("tray icon failed to load; the desktop may show a fallback icon")
        if not self._tray.supportsMessages():
            log.warning("desktop notifications are unavailable in this session")

    def set_tooltip(self, text: str) -> None:
        self._tray.setToolTip(text)

    def show_message(self, title: str, body: str, timeout_ms: int = 10000) -> None:
        self._tray.showMessage(title, body, self._icon, timeout_ms)

    # Tray states. Phase 2 adds per-state icons (badge, reboot, warning, busy).
    def show_idle(self) -> None:
        self._has_pending_update = False
        log.info("tray state: idle")

    def show_update_available(self) -> None:
        self._has_pending_update = True
        log.info("tray state: update available")

    def _on_message_clicked(self) -> None:
        log.info("notification clicked")
        if self._has_pending_update:
            self.open_update_requested.emit()

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason not in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            return
        if self._has_pending_update:
            self.open_update_requested.emit()
        else:
            self.open_main_requested.emit()
