# SPDX-FileCopyrightText: 2026 NV Guardian contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""One NV Guardian per user.

The first instance listens on a local socket. A second start (for example
the app menu's "NV Guardian" or "Uninstall NV Guardian" entry while the tray
app is already running) sends one word, ``show`` or ``uninstall``, and exits;
the running instance opens that page.
"""

from __future__ import annotations

import logging
import os

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from nvidia_guardian.constants import APP_ID

log = logging.getLogger(__name__)

COMMANDS = ("show", "uninstall")
TIMEOUT_MS = 1000


def server_name(fake: bool = False) -> str:
    """Per user; a fake-backend run never talks to the real one."""
    return f"{APP_ID}-{os.getuid()}" + ("-fake" if fake else "")


def send_to_running(name: str, command: str) -> bool:
    """True if another instance got ``command`` (then this one should exit)."""
    sock = QLocalSocket()
    sock.connectToServer(name)
    if not sock.waitForConnected(TIMEOUT_MS):
        return False
    sock.write((command + "\n").encode("ascii"))
    sock.flush()
    sock.waitForBytesWritten(TIMEOUT_MS)
    sock.disconnectFromServer()
    return True


class InstanceServer(QObject):
    command = Signal(str)   # "show" or "uninstall"

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self._server.newConnection.connect(self._on_connection)

    def listen(self, name: str) -> bool:
        if self._server.listen(name):
            return True
        # Nothing answered (send_to_running failed), so the socket is stale.
        QLocalServer.removeServer(name)
        ok = self._server.listen(name)
        if not ok:
            log.warning("single instance: can't listen on %s: %s", name,
                        self._server.errorString())
        return ok

    def close(self) -> None:
        self._server.close()

    def _on_connection(self) -> None:
        while self._server.hasPendingConnections():
            sock = self._server.nextPendingConnection()
            sock.readyRead.connect(lambda s=sock: self._read(s))
            sock.disconnected.connect(lambda s=sock: self._read(s))

    def _read(self, sock: QLocalSocket) -> None:
        if not sock.canReadLine():
            return
        word = bytes(sock.readLine().data()).decode("ascii", "replace").strip()
        if word in COMMANDS:
            log.info("single instance: another start asked to %s", word)
            self.command.emit(word)
