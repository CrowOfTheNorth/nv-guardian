"""Qt widgets, run offscreen."""

import pytest

from nvidia_guardian.constants import UPDATE_WINDOW_SIZE
from nvidia_guardian.models import DriverVersionInfo


@pytest.fixture
def update_window(qapp):
    from nvidia_guardian.ui.update_window import UpdateWindow

    window = UpdateWindow()
    window.open("NVIDIA GeForce RTX 5080", "620.85.02", "620.85.03")
    yield window
    window.window.close()


def test_update_window_header_and_size(update_window):
    assert "RTX 5080" in update_window.header_details.text()
    assert update_window.header_versions.text() == "Current: 620.85.02\nAvailable: 620.85.03"
    size = update_window.window.size()
    assert (size.width(), size.height()) == UPDATE_WINDOW_SIZE


def test_update_window_has_no_fake_content(update_window):
    assert update_window.notes_view.toPlainText() == "Release notes unavailable."
    assert update_window.step_statuses() == {}
    assert update_window.progress_value() == 0


def test_update_button_disabled_and_does_nothing(update_window):
    fired = []
    update_window.update_requested.connect(fired.append)
    update_window._show_progress_page()
    assert update_window.update_button.isEnabled() is False
    update_window.update_button.click()
    assert fired == []


def test_update_button_emits_when_enabled(update_window):
    fired = []
    update_window.update_requested.connect(fired.append)
    update_window.set_update_enabled(True)
    update_window._show_progress_page()
    update_window.update_button.click()
    assert fired == ["620.85.03"]


def test_steps_and_progress_are_set_from_outside(update_window):
    from nvidia_guardian.ui.update_window import STEP_COMPLETED, STEP_IN_PROGRESS, STEP_PENDING

    update_window.set_steps(["Pull image", "Install kmod"])
    update_window.set_step_status("Pull image", STEP_COMPLETED)
    update_window.set_step_status("Install kmod", STEP_IN_PROGRESS)
    update_window.set_progress(1, 2)
    assert update_window.step_statuses() == {"Pull image": STEP_COMPLETED, "Install kmod": STEP_IN_PROGRESS}
    assert update_window.progress_value() == 50
    with pytest.raises(ValueError):
        update_window.set_step_status("Nope", STEP_PENDING)


def test_tray_menu_and_pending_state(qapp):
    from nvidia_guardian.ui.tray import TrayIcon

    tray = TrayIcon()
    assert tray.menu_texts() == ["Open NVIDIA Guardian", "Quit"]
    opened = []
    tray.open_update_requested.connect(lambda: opened.append("update"))
    tray.open_main_requested.connect(lambda: opened.append("main"))

    tray._on_message_clicked()               # no pending update: ignored
    tray.show_update_available()
    tray._on_message_clicked()
    from PySide6.QtWidgets import QSystemTrayIcon
    tray._on_activated(QSystemTrayIcon.ActivationReason.Trigger)
    tray.show_idle()
    tray._on_activated(QSystemTrayIcon.ActivationReason.Trigger)
    assert opened == ["update", "update", "main"]


def test_tray_icon_asset_loads(qapp):
    from nvidia_guardian.ui.resources import tray_icon

    assert not tray_icon().isNull()


def test_status_window_detects_on_worker_thread(qapp):
    from PySide6.QtCore import QThread, QThreadPool

    from nvidia_guardian.ui.status_window import StatusWindow

    threads = []

    def fake_detect():
        threads.append(QThread.currentThread())
        return DriverVersionInfo("NVIDIA GeForce RTX 5080", "620.85.02")

    window = StatusWindow(detect_fn=fake_detect)
    window.refresh()
    QThreadPool.globalInstance().waitForDone(5000)
    qapp.processEvents()
    assert threads and threads[0] is not qapp.thread()
    assert window.gpu_label.text() == "GPU: NVIDIA GeForce RTX 5080"
    assert window.driver_label.text() == "Loaded driver: 620.85.02"
    assert window.refresh_button.isEnabled()


def test_status_window_reports_failure(qapp):
    from PySide6.QtCore import QThreadPool

    from nvidia_guardian.ui.status_window import StatusWindow

    def broken():
        raise RuntimeError("boom")

    window = StatusWindow(detect_fn=broken)
    window.refresh()
    QThreadPool.globalInstance().waitForDone(5000)
    qapp.processEvents()
    assert "failed" in window.gpu_label.text()
