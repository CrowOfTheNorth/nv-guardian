# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Controller end to end with --fake-backend fixtures: popup, skip/snooze,
watcher refresh, update runs and their end states. Nothing touches the system."""

import json
import re

import pytest
from PySide6.QtCore import QObject, Signal

from conftest import wait_until
from nvidia_guardian.backend import FakeBackend
from nvidia_guardian.settings import load_settings
from nvidia_guardian.snapshot import HELD_SECURITY_TEXT, TRAY_OK, TRAY_REBOOT, TRAY_UPDATE, TRAY_WARNING
from nvidia_guardian.ui.notifications import (
    ACTION_DISMISSED,
    ACTION_LATER,
    ACTION_SKIP,
    ACTION_UPDATE,
    UpdatePromptResult,
)
from nvidia_guardian.ui.update_page import (
    END_CANCELLED,
    END_FAILED,
    END_REBOOT,
    STEP_COMPLETED,
    STEP_FAILED,
)

NEW = ("625.12.04", "7.4.2-200.fc45.x86_64")


class FakeNotifications:
    def __init__(self):
        self.shown = []
        self.callback = None
        self.closed = 0
        self.actions = []  # (title, body, button, callback, urgent)
        self.actions_closed = 0

    def notify_action(self, title, body, label, callback, urgent=False):
        self.actions.append((title, body, label, callback, urgent))

    def close_action(self):
        self.actions_closed += 1

    def show_update_available(self, text, days, callback):
        self.shown.append((text, days))
        self.callback = callback

    def close(self):
        self.closed += 1

    def choose(self, action, days=None):
        self.callback(UpdatePromptResult(action, days))


class FakeFetcher(QObject):
    finished = Signal(str, object)

    def __init__(self):
        super().__init__()
        self.requested = []

    def fetch(self, version):
        self.requested.append(version)


@pytest.fixture
def app_env(qapp, scenario, tmp_path):
    from nvidia_guardian.controller import AppController
    from nvidia_guardian.events import LocalEventBus
    from nvidia_guardian.models import DriverVersionInfo
    from nvidia_guardian.ui.main_window import MainWindow
    from nvidia_guardian.ui.tray import TrayIcon

    made = []

    def make(name, **kw):
        d = scenario(name)
        tray = TrayIcon(label="FAKE BACKEND")
        notes = FakeNotifications()
        main = MainWindow(label="FAKE BACKEND", fetcher=FakeFetcher(),
                          detect_fn=lambda: DriverVersionInfo("NVIDIA GeForce RTX 5080", "620.85.02"))
        window = main.update_page
        ctl = AppController(FakeBackend(d), tray, notes, main, bus=LocalEventBus(),
                            settings_file=tmp_path / "settings.json",
                            autostart_file=tmp_path / "autostart" / "nv-guardian.desktop", **kw)
        messages = []
        ctl.message.connect(lambda t, b: messages.append(b))
        ctl.start()
        assert wait_until(qapp, lambda: ctl.snapshot is not None)
        made.append((ctl, window))
        return ctl, tray, notes, window, messages, d

    yield make
    for ctl, window in made:
        ctl.stop()
        ctl.main.close()


def run_update(qapp, ctl):
    assert ctl.start_update()
    assert wait_until(qapp, lambda: not ctl.busy())


def test_update_available_popup_and_update_now(qapp, app_env):
    ctl, tray, notes, window, _, _ = app_env("update-available")
    assert tray.state.kind == TRAY_UPDATE
    assert notes.shown == [("NVIDIA 625.12.04 is available. Includes a Linux system update.", 1)]
    assert "Install driver update…" in tray.menu_texts()
    notes.choose(ACTION_UPDATE)
    assert window.is_visible()
    assert window.header_label.text() == "620.85.02 → 625.12.04"
    assert window._fetcher.requested == ["625.12.04"]


def test_popup_once_per_session(qapp, app_env):
    ctl, tray, notes, *_ = app_env("update-available")
    notes.choose(ACTION_DISMISSED)
    ctl.refresh()
    assert wait_until(qapp, lambda: not ctl.loader.is_loading())
    assert len(notes.shown) == 1


def test_held_popup_has_security_sentence(qapp, app_env):
    _, _, notes, *_ = app_env("held-20-days")
    assert notes.shown[0][0].endswith(HELD_SECURITY_TEXT)


def test_remind_me_later_snoozes_and_saves(qapp, app_env, tmp_path):
    ctl, tray, notes, *_ = app_env("update-available")
    notes.choose(ACTION_LATER, 3)
    saved = load_settings(tmp_path / "settings.json")
    assert saved.is_snoozed(NEW) and not saved.is_snoozed(("626.0", NEW[1]))
    ctl.refresh()
    assert wait_until(qapp, lambda: not ctl.loader.is_loading())
    assert len(notes.shown) == 1  # still snoozed
    assert tray.state.kind == TRAY_UPDATE  # badge stays while snoozed


def test_skip_then_newer_version_via_watcher(qapp, app_env, tmp_path):
    ctl, tray, notes, window, _, d = app_env("update-available")
    notes.choose(ACTION_SKIP)
    assert load_settings(tmp_path / "settings.json").is_skipped(NEW)
    assert tray.state.kind == TRAY_OK
    assert "Install driver update…" in tray.menu_texts()  # still installable on demand

    # signed-nvidia check-update writes a newer version (atomic replace).
    av = json.loads((d / "available.json").read_text())
    av["available_driver"] = "625.20.01"
    tmp = d / "available.json.new"
    tmp.write_text(json.dumps(av))
    tmp.replace(d / "available.json")
    assert wait_until(qapp, lambda: len(notes.shown) == 2)
    assert "625.20.01" in notes.shown[1][0]
    assert tray.state.kind == TRAY_UPDATE


def test_notifications_off_no_popup(qapp, app_env, tmp_path):
    (tmp_path / "settings.json").write_text('{"notifications_enabled": false}')
    _, tray, notes, *_ = app_env("update-available")
    assert notes.shown == [] and tray.state.kind == TRAY_UPDATE


def test_update_success_reboot_flow(qapp, app_env):
    ctl, tray, notes, window, _, _ = app_env("update-available")
    notes.choose(ACTION_UPDATE)
    kinds = []
    ctl.runner.started.connect(lambda a: kinds.append(tray.state.kind))
    assert ctl.start_update()
    assert tray.state.kind == "busy"
    assert not ctl.can_quit()
    assert wait_until(qapp, lambda: not ctl.busy())
    statuses = window.step_statuses()
    assert len(statuses) == 11 and set(statuses.values()) == {STEP_COMPLETED}
    assert window.end_state == END_REBOOT and window.progress_value() == 100
    assert window.reboot_button.isVisibleTo(window.widget) and window.later_button.isVisibleTo(window.widget)
    assert "[FAKE BACKEND]" in window.output_text()
    assert "@@PROGRESS" not in window.output_text()

    done = []
    ctl.runner.finished.connect(lambda a, c: done.append((a, c)))
    window.reboot_button.click()
    assert wait_until(qapp, lambda: done) and done == [("reboot", 0)]


def test_update_failure(qapp, app_env):
    ctl, tray, notes, window, _, _ = app_env("update-fails")
    notes.choose(ACTION_UPDATE)
    run_update(qapp, ctl)
    assert window.end_state == END_FAILED
    assert list(window.step_statuses().values())[-1] == STEP_FAILED
    assert len(window.step_statuses()) == 3
    assert window.progress_value() < 100
    assert window.details_visible()
    assert window.result_label.text() == "The update didn't finish. See the details below."
    assert "(finished with exit code 1)" in window.output_text()  # details only
    assert window.update_button.isEnabled()  # retry
    assert "completed successfully" not in window.output_text()


@pytest.mark.parametrize("code", [126, 127])
def test_update_auth_cancelled(qapp, app_env, code):
    ctl, tray, notes, window, _, d = app_env("update-available")
    (d / "update.exit").write_text(f"{code}\n")
    (d / "update.out").write_text("")
    notes.choose(ACTION_UPDATE)
    run_update(qapp, ctl)
    assert window.end_state == END_CANCELLED
    assert window.step_statuses() == {} and window.progress_value() == 0


def test_check_now_up_to_date(qapp, app_env):
    ctl, tray, notes, window, messages, _ = app_env("up-to-date")
    assert tray.state.kind == TRAY_OK and notes.shown == []
    assert ctl.check_now()
    assert wait_until(qapp, lambda: messages)
    assert messages[0].startswith("No driver update is available.")


def test_check_now_reprompts_dismissed_update(qapp, app_env):
    ctl, tray, notes, *_ = app_env("update-available")
    notes.choose(ACTION_DISMISSED)
    ctl.check_now()
    assert wait_until(qapp, lambda: len(notes.shown) == 2)


def test_check_now_skipped_explains(qapp, app_env):
    ctl, tray, notes, window, messages, _ = app_env("update-available")
    notes.choose(ACTION_SKIP)
    ctl.check_now()
    assert wait_until(qapp, lambda: messages)
    assert "skipped" in messages[0] and len(notes.shown) == 1


def test_check_now_offline(qapp, app_env):
    ctl, tray, notes, window, messages, _ = app_env("offline")
    assert tray.state.kind == TRAY_WARNING and tray.state.title.startswith("Couldn't check")
    assert "skopeo" not in tray.tooltip()  # backend error text stays out of the tray
    ctl.check_now()
    assert wait_until(qapp, lambda: messages)
    assert messages[0] == "Couldn't check for driver updates. NV Guardian will try again later."


def test_cant_verify_new_drivers(qapp, app_env):
    """Tray state and Driver update page, never a popup; the reason only in the details."""
    from nvidia_guardian.snapshot import CANT_VERIFY, CHECK_FAILED

    ctl, tray, notes, page, messages, d = app_env("cant-verify")
    assert tray.state.kind == TRAY_WARNING and tray.state.title == CANT_VERIFY
    assert ctl.open_update_window() is False
    for _ in range(3):  # at the start, after a manual check, after another one
        assert page.header_label.text() == "New drivers can't be verified"
        assert page.subtitle_label.text() == CANT_VERIFY
        assert "signature verification failed" in page.output_text() and not page.details_visible()
        assert "signature" not in tray.tooltip()
        assert CANT_VERIFY in ctl.home.updates_label.text()
        assert CHECK_FAILED not in ctl.home.updates_label.text()
        assert not page.check_button.isHidden() and page.update_button.isHidden()
        loaded = []
        ctl.snapshot_changed.connect(loaded.append)
        assert ctl.check_now() and wait_until(qapp, lambda: loaded and not ctl.busy())
    assert messages == [] and notes.shown == []
    # Verified again: all of it goes away.
    av = json.loads((d / "available.json").read_text())
    av.update(unverified=False, error=None, update_available=False)
    (d / "available.json").write_text(json.dumps(av))
    ctl.refresh()
    assert wait_until(qapp, lambda: tray.state.kind == TRAY_OK)
    assert page.header_label.text() == "No driver update available" and page.output_text() == ""


def test_unverified_update_is_never_offered(qapp, app_env):
    from nvidia_guardian.models import AvailableInfo

    av = AvailableInfo(update_available=True, available_driver="1", available_kernel="2")
    assert av.has_update
    av.unverified = True
    assert not av.has_update and av.update_key is None


def test_reboot_pending(qapp, app_env):
    ctl, tray, notes, window, *_ = app_env("reboot-pending")
    assert tray.state.kind == TRAY_REBOOT and notes.shown == []
    assert ctl.open_update_window() is False
    assert window.is_visible() and window.header_label.text() == "No driver update available"


def test_setup_incomplete_readiness(qapp, app_env):
    from nvidia_guardian.ui.main_window import PAGE_COMPAT

    ctl, tray, notes, *_ = app_env("setup-incomplete")
    assert tray.state.kind == TRAY_WARNING
    tray.readiness_requested.emit()
    page = ctl.compat
    assert ctl.main.is_showing(PAGE_COMPAT)
    lines = page.lines()
    assert len(lines) == 12
    assert "✘  Startup settings needed by anti-cheat games are missing." in lines
    assert "✔  Secure Boot" in lines
    assert not any("kargs" in l or "MOK" in l for l in lines)
    assert "Not ready" in page.summary.text()
    assert page.details.isHidden()
    assert "fix: sudo signed-nvidia kargs --apply" in page.details.toPlainText()


def test_settings_page_applies(qapp, app_env, tmp_path):
    """Every change is saved at once, like other KDE apps: there's no Save button."""
    from nvidia_guardian.ui.main_window import PAGE_SETTINGS

    ctl, tray, notes, *_ = app_env("update-available")
    notes.choose(ACTION_SKIP)
    tray.settings_requested.emit()
    assert ctl.main.is_showing(PAGE_SETTINGS)
    page = ctl.settings_page
    assert not hasattr(page, "save_button")
    assert page.skipped_label.text() == "Skipped: NVIDIA 625.12.04"
    saved = lambda: load_settings(tmp_path / "settings.json")  # noqa: E731
    page.notifications.click()
    assert saved().notifications_enabled is False
    page.snooze.setCurrentIndex(page.snooze.findData(7))
    page.snooze.activated.emit(page.snooze.currentIndex())
    assert saved().default_snooze_days == 7
    page.clear_skip.click()
    assert saved().skipped_driver is None and not page.clear_skip.isEnabled()
    autostart = tmp_path / "autostart" / "nv-guardian.desktop"
    page.autostart.click()
    assert autostart.is_file()
    page.autostart.click()
    assert not autostart.exists()
    assert page.error_label.isHidden()


def test_one_window_and_navigation(qapp, app_env):
    from PySide6.QtWidgets import QApplication

    from nvidia_guardian.ui.main_window import (
        PAGE_COMPAT, PAGE_HOME, PAGE_SETTINGS, PAGE_SETUP, PAGE_UPDATE)
    from nvidia_guardian.ui.notifications import ACTION_DETAILS

    ctl, tray, notes, window, *_ = app_env("update-available")
    main = ctl.main
    notes.choose(ACTION_DETAILS)                       # popup "Details" → Driver update page
    assert main.is_showing(PAGE_UPDATE) and not window.skip_button.isHidden()
    tray.open_main_requested.emit()
    assert main.is_showing(PAGE_HOME)
    assert not main.home.update_card.isHidden()
    main.home.view_update_button.click()               # in-app button → Driver update page
    assert main.is_showing(PAGE_UPDATE)
    for row, page in enumerate((PAGE_HOME, PAGE_UPDATE, PAGE_COMPAT, PAGE_SETUP, PAGE_SETTINGS)):
        main.nav.setCurrentRow(row)                    # the sidebar
        assert main.is_showing(page), page
    main.compat.setup_button.click()
    assert main.is_showing(PAGE_SETUP)
    tops = [w for w in QApplication.topLevelWidgets() if w.isVisible()]
    assert tops == [main]                              # nothing else opened a window


def test_update_page_snooze_and_skip(qapp, app_env, tmp_path):
    from nvidia_guardian.ui.main_window import PAGE_HOME

    ctl, tray, notes, window, *_ = app_env("update-available")
    notes.choose(ACTION_UPDATE)
    window.snooze_combo.setCurrentIndex(window.snooze_combo.findData(3))
    window.snooze_button.click()
    s = load_settings(tmp_path / "settings.json")
    assert s.snoozed_driver == NEW[0] and ctl.main.is_showing(PAGE_HOME)
    ctl.open_update_window()
    window.skip_button.click()
    assert load_settings(tmp_path / "settings.json").skipped_driver == NEW[0]
    assert tray.state.kind == TRAY_OK


def test_sidebar_disabled_while_running(qapp, app_env):
    ctl, tray, notes, window, *_ = app_env("update-available")
    notes.choose(ACTION_UPDATE)
    assert ctl.start_update()
    assert not ctl.main.nav.isEnabled()
    assert wait_until(qapp, lambda: not ctl.busy())
    assert ctl.main.nav.isEnabled()


def test_window_geometry_is_remembered(qapp, app_env, tmp_path):
    ctl, *_ = app_env("up-to-date")
    ctl.open_home()
    ctl.main.close()
    saved = load_settings(tmp_path / "settings.json").window_geometry
    # The offscreen test screen is smaller than the window, so Qt clamps a
    # restored size; check the saved state itself round-trips instead.
    assert saved == ctl.main.geometry_hex()
    assert ctl.main.restoreGeometry(bytes.fromhex(saved))


def test_tray_menu_check_runs_helper(qapp, app_env):
    ctl, tray, *_ = app_env("up-to-date")
    started = []
    ctl.runner.started.connect(started.append)
    tray.check_action.trigger()
    assert started == ["check-update"]
    assert not tray.check_action.isEnabled()  # busy
    assert wait_until(qapp, lambda: not ctl.busy())
    assert tray.check_action.isEnabled()


@pytest.mark.parametrize("name", ["up-to-date", "update-available"])
def test_checking_is_shown_while_a_check_runs(qapp, app_env, name):
    from nvidia_guardian.constants import CHECKING_TEXT

    ctl, tray, _, page, *_ = app_env(name)
    ctl.open_update_window()
    buttons = [b for b in (page.check_button, page.update_button, page.skip_button) if not b.isHidden()]
    assert buttons and page._checking_box.isHidden()
    assert ctl.check_now()
    for _ in range(2):
        assert not page._checking_box.isHidden() and page.checking_label.text() == CHECKING_TEXT
        assert (page.checking_bar.minimum(), page.checking_bar.maximum()) == (0, 0)  # moving
        assert page.header_label.isHidden() == (name == "up-to-date")  # no result claimed yet
        assert not any(b.isEnabled() for b in buttons)
        ctl.on_snapshot(ctl.snapshot)  # a refresh in the middle changes nothing
    assert tray.state.kind == "busy" and tray.state.title == CHECKING_TEXT
    assert CHECKING_TEXT in tray.tooltip()
    assert wait_until(qapp, lambda: not ctl.busy())
    assert page._checking_box.isHidden() and not page.header_label.isHidden()
    assert all(b.isEnabled() for b in buttons)
    assert tray.state.title != CHECKING_TEXT


def test_other_actions_dont_say_checking(qapp, app_env):
    ctl, tray, _, page, *_ = app_env("update-available")
    ctl.open_update_window()
    assert ctl.start_update()
    assert page._checking_box.isHidden() and tray.state.title == "Working…"
    assert wait_until(qapp, lambda: not ctl.busy())


def test_update_waits_for_the_daily_check(qapp, app_env):
    from nvidia_guardian.constants import EXIT_BUSY, NOTHING_CHANGED_TEXT

    ctl, _, _, page, *_, d = app_env("update-available")
    ctl.open_update_window()
    waiting = "Waiting for another check or update to finish"
    out = (d / "update.out").read_text()
    (d / "update.out").write_text(f"@@PROGRESS 1 10 {waiting}\n" + out)
    assert ctl.start_update() and wait_until(qapp, lambda: not ctl.busy())
    assert page.end_state == END_REBOOT and page.step_statuses()[waiting] == STEP_COMPLETED
    # It never ended: plain words, details stay folded, can try again.
    (d / "update.out").write_text(f"@@PROGRESS 1 10 {waiting}\n")
    (d / "update.exit").write_text(f"{EXIT_BUSY}\n")
    assert ctl.start_update() and wait_until(qapp, lambda: not ctl.busy())
    assert page.result_label.text() == NOTHING_CHANGED_TEXT[EXIT_BUSY]
    assert not page.details_visible() and page.update_button.text() == "Try again"
    assert not any(w in NOTHING_CHANGED_TEXT[EXIT_BUSY].lower() for w in FORBIDDEN)


def test_failed_install_undone_or_not(qapp, app_env):
    """The failed step is never shown as finished, and leftovers are listed."""
    from nvidia_guardian.constants import EXIT_LEFTOVERS, EXIT_UNDONE, NOTHING_CHANGED_TEXT

    ctl, _, _, page, *_, d = app_env("update-available")
    ctl.open_update_window()
    installing, undoing = "Installing the new kernel and driver", "Putting everything back the way it was"
    out = f"@@PROGRESS 5 10 {installing}\n@@PROGRESS-UNDO 5 10 {undoing}\n"
    (d / "update.out").write_text(out)
    (d / "update.exit").write_text(f"{EXIT_UNDONE}\n")
    assert ctl.start_update() and wait_until(qapp, lambda: not ctl.busy())
    assert page.end_state == END_FAILED and page.result_label.text() == NOTHING_CHANGED_TEXT[EXIT_UNDONE]
    assert page.step_statuses() == {installing: STEP_FAILED, undoing: STEP_COMPLETED}
    left = "The package nvidia-kmod-common-3:620.85.02-1.fc45.noarch is still installed."
    (d / "update.out").write_text(out + f"@@LEFT {left}\n@@LEFT Second thing.\n")
    (d / "update.exit").write_text(f"{EXIT_LEFTOVERS}\n")
    assert ctl.start_update() and wait_until(qapp, lambda: not ctl.busy())
    assert f"• {left}\n• Second thing." in page.result_label.text()
    assert "@@" not in page.result_label.text() + page.output_text()
    assert page.step_statuses() == {installing: STEP_FAILED, undoing: STEP_FAILED}
    assert page.details_visible() and page.update_button.text() == "Try again"


def test_check_while_another_is_running(qapp, app_env):
    from nvidia_guardian.constants import CHECK_BUSY_TEXT

    ctl, *_, d = app_env("update-available")
    (d / "check-update.exit").write_text("50\n")
    said = []
    ctl.message.connect(lambda title, text: said.append(text))
    assert ctl.check_now()
    assert wait_until(qapp, lambda: not ctl.busy())
    assert said == [CHECK_BUSY_TEXT]  # not "couldn't check"
    assert not any(word in CHECK_BUSY_TEXT.lower() for word in FORBIDDEN)


# The plan's wording rule: no internal names on normal screens.
FORBIDDEN = ("check-update", "signed-nvidia", "mok", "kargs", "polkit", "pkexec", "exit code",
             "initramfs", "skopeo", "akmod", "adopt", ".json", "@@progress",
             "fc45", "x86_64", "nvidia guardian")


QUOTED = re.compile(r"“[^”]*”")  # exact blue-screen words, e.g. “Enroll MOK”


def visible_page_texts(main):
    """Texts a user can see on the current page (not inside a "Show details" log)."""
    from PySide6.QtWidgets import QCheckBox, QLabel, QPlainTextEdit, QPushButton

    page = main.stack.currentWidget()
    logs = [w for w in page.findChildren(QPlainTextEdit)]
    texts = [main.windowTitle(), *main.nav_texts()]
    for cls in (QLabel, QPushButton, QCheckBox):
        for w in page.findChildren(cls):
            if not w.isVisibleTo(main) or any(log.isAncestorOf(w) for log in logs):
                continue
            if w is main.update_page.builds_label:     # exact builds belong here (CrowOfTheNorth)
                continue
            texts.append(QUOTED.sub("", w.text()))
    return texts


@pytest.mark.parametrize("name", ["up-to-date", "update-available", "held-20-days", "reboot-pending",
                                  "offline", "cant-verify", "update-fails",
                                  "setup-incomplete"])
def test_no_internal_names_on_normal_screens(qapp, app_env, name):
    from nvidia_guardian.ui.main_window import PAGES

    ctl, tray, notes, window, messages, _ = app_env(name)
    if ctl.open_update_window():
        run_update(qapp, ctl)
    ctl.check_now()
    assert wait_until(qapp, lambda: not ctl.busy() and not ctl.loader.is_loading())
    texts = [tray.tooltip(), *tray.menu_texts()] + [t for t, _ in notes.shown] + messages
    texts += list(window.step_statuses())
    for key, _title in PAGES:
        ctl.navigate(key)
        if key == "setup":
            a = ctl.assistant
            assert wait_until(qapp, lambda: a.page_name not in (None, "loading"))
        texts += visible_page_texts(ctl.main)
    bad = [t for t in texts if any(f in t.lower() for f in FORBIDDEN)]
    assert bad == []
