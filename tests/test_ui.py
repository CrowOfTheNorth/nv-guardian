# SPDX-FileCopyrightText: 2026 NV Guardian contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Qt widgets on their own, run offscreen."""

import json

import pytest
from PySide6.QtWidgets import QSystemTrayIcon

from nvidia_guardian.backend import Progress
from nvidia_guardian.models import AvailableInfo, DriverVersionInfo, StatusInfo
from nvidia_guardian.snapshot import TRAY_STATES, TrayState

AV = AvailableInfo(update_available=True, current_driver="620.85.02", current_kernel="7.3.6",
                   available_driver="625.12.04", available_kernel="7.4.2", held_days=0)


class NoFetch:
    def __init__(self):
        from PySide6.QtCore import QObject, Signal

        class F(QObject):
            finished = Signal(str, object)

            def fetch(self, version):
                self.version = version

        self.obj = F()


@pytest.fixture
def main_window(qapp):
    from nvidia_guardian.ui.main_window import MainWindow

    m = MainWindow(fetcher=NoFetch().obj, detect_fn=lambda: DriverVersionInfo("x", "y"))
    yield m
    m.close()


@pytest.fixture
def update_window(main_window):
    page = main_window.update_page
    page.open(AV, StatusInfo(loaded_driver="620.85.02", running_kernel="7.3.6"), "RTX 5080")
    return page


def test_update_window_header_and_builds(update_window):
    assert update_window.header_label.text() == "620.85.02 → 625.12.04"
    # Exact builds right under the header, always visible (CrowOfTheNorth's correction).
    builds = update_window.builds_label
    assert builds.isVisibleTo(update_window.widget)
    assert builds.text() == ("Current:  NVIDIA 620.85.02  ·  Linux 7.3.6\n"
                             "Available:  NVIDIA 625.12.04  ·  Linux 7.4.2\n"
                             "Graphics card:  RTX 5080")
    assert update_window.subtitle_label.isHidden()
    assert "together with a Linux system update" in update_window.what_label.text()
    assert "reboot is needed" in update_window.what_label.text()
    assert update_window.held_label.isHidden()
    assert not update_window.details_visible()


def test_update_page_lives_in_the_main_window(qapp, main_window, update_window):
    from PySide6.QtWidgets import QWidget

    from nvidia_guardian.ui.main_window import PAGE_UPDATE

    assert update_window.widget.window() is main_window
    assert main_window.is_showing(PAGE_UPDATE) and update_window.is_visible()
    assert main_window.nav.currentItem().text() == "Driver update"
    for w in update_window.widget.findChildren(QWidget):
        assert "monospace" not in w.styleSheet() and "#111" not in w.styleSheet()
    assert (main_window.width(), main_window.height()) == (940, 720)
    # Laid out from the top: the content is no taller than it needs to be.
    qapp.processEvents()
    assert update_window.widget.height() <= update_window.widget.sizeHint().height() + 2


def test_kernel_only_update_wording(qapp):
    from nvidia_guardian.ui.update_page import UpdatePage

    w = UpdatePage(fetcher=NoFetch().obj)
    w.open(AvailableInfo(update_available=True, current_driver="620.85.02", current_kernel="7.3.6",
                         available_driver="620.85.02", available_kernel="7.4.2"), None)
    assert w.header_label.text() == "NVIDIA 620.85.02"
    assert "Linux system update" in w.subtitle_label.text()
    w.widget.close()


def test_update_window_has_no_fake_content(update_window):
    from nvidia_guardian.ui.update_page import NOTES_LINK_TEXT

    # The GitHub release page link is usable before GitHub answers.
    assert NOTES_LINK_TEXT in update_window.notes_text()
    assert "releases/tag/625.12.04" in update_window.notes_text()
    assert update_window.step_statuses() == {} and update_window.progress_value() == 0
    assert update_window.end_state is None


def test_release_notes_link_and_unavailable(update_window):
    from nvidia_guardian.ui.update_page import NOTES_LINK_TEXT, NOTES_UNAVAILABLE

    update_window._fetcher.finished.emit("625.12.04", "https://www.nvidia.com/a/")
    assert update_window.notes_text() == f'<a href="https://www.nvidia.com/a/">{NOTES_LINK_TEXT}</a>'
    update_window._fetcher.finished.emit("999.0", None)  # stale reply ignored
    assert "nvidia.com/a/" in update_window.notes_text()
    update_window._fetcher.finished.emit("625.12.04", None)  # GitHub: no such release
    assert update_window.notes_text() == NOTES_UNAVAILABLE


def test_release_notes_link_rules():
    from nvidia_guardian.ui.update_page import (
        fallback_notes_link, parse_release_notes, release_notes_link)

    body = {"body": "https://www.nvidia.com/en-us/drivers/details/289118/",
            "html_url": "https://github.com/NVIDIA/open-gpu-kernel-modules/releases/tag/620.85.02"}
    assert parse_release_notes(json.dumps(body).encode()) == body["body"]
    body["body"] = "<script>evil</script> https://www.nvidia.com/x"
    assert parse_release_notes(json.dumps(body).encode()) == body["html_url"]
    assert parse_release_notes(b'{"message": "Not Found"}') is None
    assert parse_release_notes(b"garbage") is None and parse_release_notes(None) is None
    tag = "https://github.com/NVIDIA/open-gpu-kernel-modules/releases/tag/620.85.02"
    assert release_notes_link("620.85.02", None, 404) is None          # no release: unavailable
    assert release_notes_link("620.85.02", None, None) == tag           # offline: tag page
    assert release_notes_link("620.85.02", None, 403) == tag            # rate limited
    assert fallback_notes_link("not a version") is None


def test_held_warning_in_window(qapp):
    from nvidia_guardian.ui.update_page import UpdatePage

    w = UpdatePage(fetcher=NoFetch().obj)
    w.open(AvailableInfo(update_available=True, available_driver="625", available_kernel="7.4",
                         held_days=20), None)
    assert not w.held_label.isHidden() and "security updates" in w.held_label.text()
    w.widget.close()


def test_progress_steps_from_real_lines(update_window):
    from nvidia_guardian.ui.update_page import END_DONE, STEP_COMPLETED, STEP_IN_PROGRESS

    update_window.begin_update()
    assert not update_window.update_button.isEnabled() and update_window.skip_button.isHidden()
    update_window.on_progress(Progress(1, 4, "one"))
    update_window.on_progress(Progress(2, 4, "two"))
    assert update_window.step_statuses() == {"one": STEP_COMPLETED, "two": STEP_IN_PROGRESS}
    assert update_window.progress_value() == 25
    update_window.finish(0)
    assert update_window.end_state == END_DONE
    assert update_window.step_statuses() == {"one": STEP_COMPLETED, "two": STEP_COMPLETED}
    assert update_window.progress_value() == 100
    assert update_window.update_button.isHidden() and update_window.reboot_button.isHidden()
    assert "no reboot is needed" in update_window.result_label.text()


def test_update_button_emits_once(update_window):
    fired = []
    update_window.update_requested.connect(lambda: fired.append(1))
    update_window.update_button.click()
    update_window.update_button.click()  # disabled after the first click
    assert fired == [1]


def test_details_toggle(update_window):
    update_window.begin_update()
    assert not update_window.details_visible()
    update_window.details_button.click()
    assert update_window.details_visible() and update_window.details_button.text() == "Hide details"


def test_tray_menu_and_states(qapp):
    from nvidia_guardian.ui.tray import TrayIcon

    tray = TrayIcon()
    assert tray.menu_texts() == ["Check for updates", "Open NV Guardian",
                                 "Game compatibility check", "Settings", "Quit"]
    keys = set()
    for kind in TRAY_STATES:
        tray.set_state(TrayState(kind, f"title {kind}", ["d"]))
        assert not tray._tray.icon().isNull()
        keys.add(tray.icon_cache_key())
        assert f"title {kind}" in tray.tooltip()
    assert len(keys) == len(TRAY_STATES)  # every state looks different


def test_tray_click_opens_update_or_main(qapp):
    from nvidia_guardian.ui.tray import TrayIcon

    tray = TrayIcon(label="FAKE BACKEND")
    opened = []
    tray.open_update_requested.connect(lambda: opened.append("update"))
    tray.open_main_requested.connect(lambda: opened.append("main"))
    tray._on_activated(QSystemTrayIcon.ActivationReason.Trigger)
    tray.set_state(TrayState("update", "x"), update_ready=True)
    tray._on_activated(QSystemTrayIcon.ActivationReason.Trigger)
    tray._on_activated(QSystemTrayIcon.ActivationReason.Context)
    assert opened == ["main", "update"]
    assert "FAKE BACKEND" in tray.tooltip()


def test_busy_disables_menu_actions(qapp):
    from nvidia_guardian.ui.tray import TrayIcon

    tray = TrayIcon()
    tray.set_state(TrayState("busy", "Working…"), update_ready=True)
    assert "Check for updates" not in tray.menu_texts()


def test_notify_send_args_and_output():
    from nvidia_guardian.ui.notifications import (
        ACTION_DETAILS, ACTION_DISMISSED, ACTION_SKIP, notify_send_args, parse_notify_send_output)

    args = notify_send_args("NVIDIA 625 is available (kernel 7.4).", 3, "/icon.png")
    assert args[-2:] == ["NVIDIA driver update available", "NVIDIA 625 is available (kernel 7.4)."]
    actions = [args[i + 1] for i, a in enumerate(args) if a == "--action"]
    assert actions == ["update=Update now", "later=Remind me in 3 days",
                       "skip=Skip this version", "default=Details"]
    assert parse_notify_send_output("skip\n") == ACTION_SKIP
    assert parse_notify_send_output("default\n") == ACTION_DETAILS
    assert parse_notify_send_output("") == ACTION_DISMISSED
    assert parse_notify_send_output("rm -rf\n") == ACTION_DISMISSED


def test_update_page_choices(update_window):
    got = []
    update_window.snooze_requested.connect(lambda d: got.append(("snooze", d)))
    update_window.skip_requested.connect(lambda: got.append(("skip", None)))
    update_window.snooze_combo.setCurrentIndex(update_window.snooze_combo.findData(7))
    update_window.snooze_button.click()
    update_window.skip_button.click()
    assert got == [("snooze", 7), ("skip", None)]


def test_update_page_without_update(main_window):
    page = main_window.update_page
    page.show_no_update("Last checked 5 minutes ago.")
    assert page.header_label.text() == "No driver update available"
    assert not page.check_button.isHidden() and page.update_button.isHidden()
    assert page.skip_button.isHidden() and page.builds_label.isHidden()


def test_notification_manager_actions(qapp):
    from nvidia_guardian.ui.notifications import (
        ACTION_DETAILS, ACTION_LATER, ACTION_SKIP, NotificationManager)

    got = []
    nm = NotificationManager(use_notify_send=False)
    # No notify-send: same as Details, the Driver update page opens (no dialog).
    nm.show_update_available("NVIDIA 625 is available.", 3, got.append)
    nm.handle_action(ACTION_LATER)
    nm.handle_action(ACTION_SKIP)
    nm.handle_action(ACTION_DETAILS)
    assert [(r.action, r.snooze_days) for r in got] == [
        (ACTION_DETAILS, None), (ACTION_LATER, 3), (ACTION_SKIP, None), (ACTION_DETAILS, None)]
    nm.close()


def test_notification_manager_runs_notify_send(qapp, tmp_path, monkeypatch):
    """A stub notify-send that 'clicks' Skip; the manager reports it."""
    from conftest import wait_until
    from nvidia_guardian.ui.notifications import ACTION_SKIP, NotificationManager

    stub = tmp_path / "notify-send"
    stub.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$(dirname "$0")/args"\necho skip\n')
    stub.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin")
    got = []
    nm = NotificationManager(icon_name="/icon.png")
    nm.show_update_available("NVIDIA 625 is available.", 1, got.append)
    assert wait_until(qapp, lambda: got)
    assert got[0].action == ACTION_SKIP
    assert "Skip this version" in (tmp_path / "args").read_text().replace("skip=", "")


def test_home_page_detects_on_worker_thread(qapp):
    from PySide6.QtCore import QThread, QThreadPool

    from nvidia_guardian.ui.home_page import HomePage

    threads = []

    def fake_detect():
        threads.append(QThread.currentThread())
        return DriverVersionInfo("NVIDIA GeForce RTX 5080", "620.85.02")

    window = HomePage(detect_fn=fake_detect)
    window.refresh()
    QThreadPool.globalInstance().waitForDone(5000)
    qapp.processEvents()
    assert threads and threads[0] is not qapp.thread()
    assert window.gpu_label.text() == "Graphics card: NVIDIA GeForce RTX 5080"
    assert window.driver_label.text() == "Loaded driver: 620.85.02"


def test_home_page_shows_snapshot(qapp):
    from nvidia_guardian.snapshot import Snapshot
    from nvidia_guardian.ui.home_page import HomePage

    window = HomePage(detect_fn=lambda: DriverVersionInfo("x", "y"))
    window.show_snapshot(Snapshot(status=StatusInfo(module_signer="ublue kernel"), available=AV),
                         TrayState("update", "NVIDIA 625.12.04 is available."))
    assert "Driver signed by: Universal Blue" in window.details_label.text()
    assert not window.update_card.isHidden()
    assert window.update_title.text() == "NVIDIA 625.12.04 is available."
    assert window.update_text.text() == "Includes a Linux system update."
    assert window.state_label.isHidden()
    assert "7.4.2" not in window.update_text.text() + window.updates_label.text()
    window.show_snapshot(Snapshot(), TrayState("warning", "w"))
    assert window.details_label.text() == "Couldn't read the driver status."
    assert "hasn't checked" in window.updates_label.text() and window.update_card.isHidden()


def test_home_page_reports_failure(qapp):
    from PySide6.QtCore import QThreadPool

    from nvidia_guardian.ui.home_page import HomePage

    def broken():
        raise RuntimeError("boom")

    window = HomePage(detect_fn=broken)
    window.refresh()
    QThreadPool.globalInstance().waitForDone(5000)
    qapp.processEvents()
    assert "couldn't be detected" in window.gpu_label.text()
