"""Application entry point: ``python3 -m nvidia_guardian``.

Replaces the archived ``agent/app.py`` and ``daemon/app.py`` stubs (one
process; the background part will be a systemd timer, see the plan).
"""

from __future__ import annotations

import argparse
import json
import logging
import signal
import sys
from dataclasses import asdict

from nvidia_guardian import __version__
from nvidia_guardian.constants import APP_ID, APP_NAME

log = logging.getLogger("nvidia_guardian")


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog=APP_ID, description=f"{APP_NAME} tray app")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--detect",
        action="store_true",
        help="print the detected GPU and loaded driver as JSON and exit (no GUI)",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    if args.detect:
        from nvidia_guardian.driver_info import detect

        print(json.dumps(asdict(detect()), indent=2))
        return 0

    return run_gui(sys.argv[:1])


def run_gui(qt_argv: list[str]) -> int:
    # Qt is imported here so --version/--detect work without a display.
    from PySide6.QtWidgets import QApplication

    from nvidia_guardian.controller import AppController
    from nvidia_guardian.ui.notifications import TrayNotificationManager
    from nvidia_guardian.ui.resources import tray_icon
    from nvidia_guardian.ui.status_window import StatusWindow
    from nvidia_guardian.ui.tray import TrayIcon
    from nvidia_guardian.ui.update_window import UpdateWindow

    # Let Ctrl+C in a terminal end the Qt event loop.
    signal.signal(signal.SIGINT, signal.SIG_DFL)

    app = QApplication(qt_argv)
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName(APP_ID)
    app.setWindowIcon(tray_icon())

    status_window = StatusWindow()
    update_window = UpdateWindow()
    tray = TrayIcon()
    notifications = TrayNotificationManager(tray)
    controller = AppController(tray=tray, notifications=notifications, update_window=update_window)

    def show_main() -> None:
        status_window.show()
        status_window.raise_()
        status_window.activateWindow()

    def on_detected(info) -> None:
        if info is not None:
            tray.set_tooltip(f"{APP_NAME}\n{info.gpu_model}\nDriver {info.installed_version}")

    tray.open_main_requested.connect(show_main)
    tray.open_update_requested.connect(lambda: controller.open_update_window())
    tray.quit_requested.connect(app.quit)
    status_window.detected.connect(on_detected)

    controller.start()
    status_window.refresh()

    if TrayIcon.is_available():
        app.setQuitOnLastWindowClosed(False)
        tray.show()
    else:
        # No tray (e.g. some sessions): run as a normal window instead.
        log.warning("no system tray available; showing the main window instead")
        show_main()

    return app.exec()
