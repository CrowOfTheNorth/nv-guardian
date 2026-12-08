# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Is there a system tray to live in? At sign-in the desktop may add it later than
NV Guardian starts, so this keeps looking for a while. Until there is one, NV Guardian
is a normal window, which can't be closed while a driver operation runs."""

from __future__ import annotations

import logging
from collections.abc import Callable

from PySide6.QtCore import QObject, QTimer

log = logging.getLogger(__name__)

LOOK_EVERY_MS = 2_000
LOOK_FOR_MS = 120_000


class TrayWatch(QObject):
    def __init__(self, app, tray, main, *, busy: Callable[[], bool], open_window: Callable[[], None],
                 quit_app: Callable[[], None], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._app, self._tray, self._main = app, tray, main
        self._busy, self._open_window, self._quit_app = busy, open_window, quit_app
        self.shown = False  # our icon was added
        self._looks_left = LOOK_FOR_MS // LOOK_EVERY_MS
        self.timer = QTimer(self)
        self.timer.setInterval(LOOK_EVERY_MS)
        self.timer.timeout.connect(self.look)
        main.may_close = self.may_close

    def start(self) -> None:
        # Also while still looking: the tray may come after the window was closed.
        self._app.setQuitOnLastWindowClosed(False)
        if not self._add_icon():
            log.warning("no system tray yet; showing the main window, and looking again for a while")
            self._open_window()
            self.timer.start()

    def _add_icon(self) -> bool:
        if not self._tray.is_available():
            return False
        self.timer.stop()
        self._tray.show()
        self.shown = True
        return True

    def look(self) -> None:
        if self._add_icon():
            log.info("the system tray is there now")
            return
        self._looks_left -= 1
        if self._looks_left > 0:
            return
        self.timer.stop()
        log.warning("no system tray; running as a normal window")
        self._app.setQuitOnLastWindowClosed(True)
        if self._main.isVisible():
            return
        if self._busy():
            self._open_window()
        else:
            self._quit_app()

    def may_close(self) -> bool:
        """With an icon in the tray, closing the window only hides it."""
        return not self._busy() or (self.shown and self._tray.is_available())
