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
    parser.add_argument(
        "--fake-backend",
        metavar="DIR",
        help="read status.json/check.json/available.json from DIR and replay "
        "DIR/<action>.out/.exit instead of calling signed-nvidia (nothing on the system changes)",
    )
    parser.add_argument("--backend", metavar="PATH", help="path to signed-nvidia")
    parser.add_argument("--helper", metavar="PATH", help="path to the root helper (run via pkexec)")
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

    return run_gui(sys.argv[:1], args)


def user_files(backend) -> dict:
    """Fake runs keep their settings and autostart entry in the private working
    copy, so a walkthrough never changes the real ones. A fixture's own
    ``settings.json`` decides first run or not: setup-* scenarios have none
    (a first run), the others say setup was confirmed earlier."""
    if not backend.fake:
        return {}
    return {"settings_file": backend.directory / "settings.json",
            "autostart_file": backend.directory / "autostart.desktop"}


def run_gui(qt_argv: list[str], args: argparse.Namespace | None = None) -> int:
    # Qt is imported here so --version/--detect work without a display.
    from PySide6.QtWidgets import QApplication

    from nvidia_guardian.backend import make_backend
    from nvidia_guardian.controller import AppController
    from nvidia_guardian.ui.notifications import NotificationManager
    from nvidia_guardian.icons import best_icon_file
    from nvidia_guardian.ui.main_window import MainWindow
    from nvidia_guardian.ui.resources import app_icon, clear_cache
    from nvidia_guardian.ui.tray import TrayIcon

    from nvidia_guardian.diagnostics import setup_file_logging

    args = args or parse_args([])
    backend = make_backend(args.fake_backend, args.backend, args.helper)
    label = "FAKE BACKEND" if backend.fake else ""
    # The rotating log (a fake run keeps it in its private working copy).
    log_file = setup_file_logging(backend.directory / "guardian.log" if backend.fake else None)
    log.info("%s %s starting; log file: %s", APP_NAME, __version__, log_file)
    log.info("backend: %s", backend.describe())

    # Let Ctrl+C in a terminal end the Qt event loop.
    signal.signal(signal.SIGINT, signal.SIG_DFL)

    app = QApplication(qt_argv)
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName(APP_ID)
    app.setWindowIcon(app_icon())

    main = MainWindow(label=label)  # the one window; every page lives in it
    tray = TrayIcon(label=label)
    notifications = NotificationManager(icon_name=best_icon_file(128))
    controller = AppController(backend, tray, notifications, main, **user_files(backend))

    def quit_app() -> None:
        if controller.can_quit():
            controller.stop()
            app.quit()

    tray.quit_requested.connect(quit_app)
    controller.message.connect(tray.show_message)
    app.aboutToQuit.connect(controller.stop)

    controller.start()
    main.home.refresh()
    # First run: opens the Setup page while setup isn't done. Once it is
    # confirmed, starts are tray-only (the tray, its menu and popups open the window).
    controller.check_setup_on_startup()

    if TrayIcon.is_available():
        app.setQuitOnLastWindowClosed(False)
        tray.show()
    else:
        # No tray (e.g. some sessions): run as a normal window instead.
        log.warning("no system tray available; showing the main window instead")
        controller.open_home()

    code = app.exec()
    clear_cache()
    return code
