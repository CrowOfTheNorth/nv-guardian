# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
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
- With the GPU temperature on (``temperature.py``), the number is on the icon. A new
  icon is only made if the number, its colour, the blinking or the status changed.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from nv_guardian.constants import APP_NAME
from nv_guardian.snapshot import TRAY_BUSY, TRAY_OK, TRAY_UPDATE, TrayState
from nv_guardian.ui.resources import state_icon
from nv_guardian.ui.temp_icon import TempLook, temperature_icon

log = logging.getLogger(__name__)

MENU_CHECK = "Check for updates"
MENU_OPEN = f"Open {APP_NAME}"
MENU_UPDATE = "Install driver update…"
MENU_READINESS = "Game compatibility check"
MENU_SETTINGS = "Settings"
MENU_TEMPERATURE = "Show GPU temperature"
MENU_QUIT = "Quit"
SIMULATED_TOOLTIP = "TEST - simulated temperature"


class TrayIcon(QObject):
    check_requested = Signal()
    open_main_requested = Signal()
    open_update_requested = Signal()
    readiness_requested = Signal()
    settings_requested = Signal()
    temperature_toggled = Signal(bool)
    quit_requested = Signal()

    def __init__(self, parent: QObject | None = None, label: str = "") -> None:
        super().__init__(parent)
        self._label = label  # e.g. "FAKE BACKEND", shown in the tooltip
        self._state = TrayState(TRAY_OK, "Starting…")
        self._temperature: TempLook | None = None
        self._temperature_lines: list[str] = []
        self._simulated = False
        self._drawn = (TRAY_OK, None)  # what the icon shows
        self._temperature_icons: dict[tuple, QIcon] = {}  # both halves of a blink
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
        self.temperature_action = self._menu.addAction(MENU_TEMPERATURE)
        self.temperature_action.setCheckable(True)
        self.temperature_action.setVisible(False)
        # triggered, not toggled: only the user's own clicks.
        self.temperature_action.triggered.connect(lambda on: self.temperature_toggled.emit(on))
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

    def set_temperature(self, look: TempLook | None, lines: list[str], simulated: bool = False) -> None:
        """``look``: the number on the icon, or None for the normal icon. ``lines``: for the tooltip."""
        self._temperature, self._temperature_lines, self._simulated = look, lines, simulated
        self._apply_icon()
        self._apply_tooltip()

    def set_temperature_option(self, available: bool, on: bool) -> None:
        self.temperature_action.setVisible(available)
        self.temperature_action.setChecked(on)

    def _apply_icon(self) -> None:
        wanted = (self._state.kind, self._temperature)
        if wanted == self._drawn:
            return
        self._drawn = wanted
        if self._temperature is None:
            self._temperature_icons.clear()
            self._tray.setIcon(state_icon(self._state.kind))
            return
        icon = self._temperature_icons.get(wanted)
        if icon is None:
            if len(self._temperature_icons) >= 2:
                del self._temperature_icons[next(iter(self._temperature_icons))]  # the oldest
            icon = self._temperature_icons[wanted] = temperature_icon(self._temperature, self._state.kind)
        self._tray.setIcon(icon)

    def _apply_tooltip(self) -> None:
        name = f"{APP_NAME} [{self._label}]" if self._label else APP_NAME
        lines = [self._state.tooltip(name), *self._temperature_lines]
        if self._simulated:  # first, so it can't be taken for a real reading
            lines.insert(0, SIMULATED_TOOLTIP)
        text = "\n".join(lines)
        if text != self._tray.toolTip():
            self._tray.setToolTip(text)

    def _apply(self) -> None:
        busy = self._state.kind == TRAY_BUSY
        self._apply_icon()
        self._status_action.setText(self._state.title)
        self.check_action.setEnabled(not busy)
        self.update_action.setEnabled(not busy)
        self._apply_tooltip()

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
