"""Controller end to end with --fake-backend fixtures: popup, skip/snooze,
watcher refresh, update runs and their end states. Nothing touches the system."""

import json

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
from nvidia_guardian.ui.update_window import (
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
    from nvidia_guardian.ui.tray import TrayIcon
    from nvidia_guardian.ui.update_window import UpdateWindow

    made = []

    def make(name, **kw):
        d = scenario(name)
        tray = TrayIcon(label="FAKE BACKEND")
        notes = FakeNotifications()
        window = UpdateWindow(fetcher=FakeFetcher(), label="FAKE BACKEND")
        ctl = AppController(FakeBackend(d), tray, notes, window, bus=LocalEventBus(),
                            settings_file=tmp_path / "settings.json",
                            autostart_file=tmp_path / "autostart" / "nvidia-guardian.desktop", **kw)
        messages = []
        ctl.message.connect(lambda t, b: messages.append(b))
        ctl.start()
        assert wait_until(qapp, lambda: ctl.snapshot is not None)
        made.append((ctl, window))
        return ctl, tray, notes, window, messages, d

    yield make
    for ctl, window in made:
        ctl.stop()
        if window.window is not None:
            window.window.close()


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
    assert len(statuses) == 8 and set(statuses.values()) == {STEP_COMPLETED}
    assert window.end_state == END_REBOOT and window.progress_value() == 100
    assert window.reboot_button.isVisibleTo(window.window) and window.later_button.isVisibleTo(window.window)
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
    assert len(window.step_statuses()) == 4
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
    assert messages[0] == "Couldn't check for driver updates. Guardian will try again later."


def test_reboot_pending(qapp, app_env):
    ctl, tray, notes, *_ = app_env("reboot-pending")
    assert tray.state.kind == TRAY_REBOOT and notes.shown == []
    assert ctl.open_update_window() is False


def test_setup_incomplete_readiness(qapp, app_env):
    from nvidia_guardian.ui.dialogs import ReadinessDialog

    ctl, tray, notes, *_ = app_env("setup-incomplete", readiness_factory=ReadinessDialog)
    assert tray.state.kind == TRAY_WARNING
    ctl.open_readiness()
    dlg = ctl._readiness
    lines = dlg.lines()
    assert len(lines) == 12
    assert "✘  Startup settings needed by anti-cheat games are missing." in lines
    assert "✔  Secure Boot" in lines
    assert not any("kargs" in l or "MOK" in l for l in lines)
    assert "Not ready" in dlg.summary.text()
    assert dlg.details.isHidden()
    assert "fix: sudo signed-nvidia kargs --apply" in dlg.details.toPlainText()
    ctl._readiness.close()


def test_settings_dialog_applies(qapp, app_env, tmp_path):
    from nvidia_guardian.ui.dialogs import SettingsDialog

    ctl, tray, notes, *_ = app_env("update-available")
    notes.choose(ACTION_SKIP)
    dialog = SettingsDialog(ctl.settings, autostart=False)
    dialog.notifications.setChecked(False)
    dialog.snooze.setCurrentIndex(dialog.snooze.findData(7))
    dialog.autostart.setChecked(True)
    dialog.clear_skip.click()
    ctl.apply_settings_dialog(dialog)
    saved = load_settings(tmp_path / "settings.json")
    assert saved.notifications_enabled is False and saved.default_snooze_days == 7
    assert saved.skipped_driver is None
    assert (tmp_path / "autostart" / "nvidia-guardian.desktop").is_file()
    dialog.autostart.setChecked(False)
    ctl.apply_settings_dialog(dialog)
    assert not (tmp_path / "autostart" / "nvidia-guardian.desktop").exists()


def test_tray_menu_check_runs_helper(qapp, app_env):
    ctl, tray, *_ = app_env("up-to-date")
    started = []
    ctl.runner.started.connect(started.append)
    tray.check_action.trigger()
    assert started == ["check-update"]
    assert not tray.check_action.isEnabled()  # busy
    assert wait_until(qapp, lambda: not ctl.busy())
    assert tray.check_action.isEnabled()


# The plan's wording rule: no internal names on normal screens.
FORBIDDEN = ("check-update", "signed-nvidia", "mok", "kargs", "polkit", "pkexec", "exit code",
             "initramfs", "skopeo", "akmod", "adopt", ".json", "@@progress",
             "fc45", "x86_64", "nvidia guardian")


def _visible_texts(ctl, tray, window):
    from PySide6.QtWidgets import QLabel, QPushButton

    texts = [tray.tooltip(), *tray.menu_texts()]
    if window.window is not None:
        details = window._details_box  # "Show details" may hold technical text
        for w in window.window.findChildren(QLabel) + window.window.findChildren(QPushButton):
            if (w.isVisibleTo(window.window) and not details.isAncestorOf(w)
                    and w is not window.builds_label):  # exact builds belong here (CrowOfTheNorth)
                texts.append(w.text())
        texts += list(window.step_statuses())
    if ctl._readiness is not None:
        texts += [ctl._readiness.summary.text(), *ctl._readiness.lines()]
    return texts


@pytest.mark.parametrize("name", ["up-to-date", "update-available", "held-20-days", "reboot-pending",
                                  "offline", "update-fails", "setup-incomplete"])
def test_no_internal_names_on_normal_screens(qapp, app_env, name):
    from nvidia_guardian.ui.dialogs import ReadinessDialog

    ctl, tray, notes, window, messages, _ = app_env(name, readiness_factory=ReadinessDialog)
    ctl.open_readiness()
    if ctl.open_update_window():
        run_update(qapp, ctl)
    ctl.check_now()
    assert wait_until(qapp, lambda: not ctl.busy() and not ctl.loader.is_loading())
    texts = _visible_texts(ctl, tray, window) + [t for t, _ in notes.shown] + messages
    bad = [t for t in texts if any(f in t.lower() for f in FORBIDDEN)]
    assert bad == []
    ctl._readiness.close()
