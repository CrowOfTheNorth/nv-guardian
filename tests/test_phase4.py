# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Phase 4A: Home summary and one check button, Settings applied at once (daily
check, restore, fortnite-on-linux cleanup, diagnostics), tray-only starts,
friendlier compatibility wording, theme-aware colours."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

import pytest

from conftest import FIXTURES, SCENARIOS, wait_until
from nvidia_guardian.backend import FakeBackend
from nvidia_guardian.fake_helper import apply_effects
from nvidia_guardian.models import AvailableInfo, CheckItem, CheckResult, StatusInfo
from nvidia_guardian.settings import load_settings
from nvidia_guardian.snapshot import Snapshot, home_status_line
from test_controller import (  # noqa: F401 (app_env is a fixture)
    FORBIDDEN, FakeFetcher, FakeNotifications, app_env, visible_page_texts)

PW = "hunter2-secret"


def runs(d: Path) -> dict:
    try:
        return json.loads((d / ".fake-runs.json").read_text())
    except FileNotFoundError:
        return {}


def settle(qapp, ctl):
    assert wait_until(qapp, lambda: not ctl.busy() and not ctl.loader.is_loading())


# ---- tray-only starts ----------------------------------------------------------------

def make_app(qapp, d: Path):
    """Like app.run_gui with --fake-backend: settings live in the working copy."""
    from nvidia_guardian.app import user_files
    from nvidia_guardian.controller import AppController
    from nvidia_guardian.events import LocalEventBus
    from nvidia_guardian.models import DriverVersionInfo
    from nvidia_guardian.ui.main_window import MainWindow
    from nvidia_guardian.ui.tray import TrayIcon

    backend = FakeBackend(d)
    main = MainWindow(label="FAKE BACKEND", fetcher=FakeFetcher(),
                      detect_fn=lambda: DriverVersionInfo("x", "y"))
    ctl = AppController(backend, TrayIcon(label="FAKE BACKEND"), FakeNotifications(), main,
                        bus=LocalEventBus(), **user_files(backend))
    ctl.start()
    assert wait_until(qapp, lambda: ctl.snapshot is not None)
    return ctl


@pytest.fixture
def started(qapp, scenario):
    made = []

    def make(name, **settings):
        d = scenario(name)
        if settings:
            (d / "settings.json").write_text(json.dumps(settings))
        ctl = make_app(qapp, d)
        made.append(ctl)
        ctl.check_setup_on_startup()
        if ctl.settings.setup_complete:
            for _ in range(20):
                qapp.processEvents()
        else:
            assert wait_until(qapp, lambda: ctl.assistant.result is not None)
        return ctl, d

    yield make
    for ctl in made:
        ctl.stop()
        ctl.main.close()


def test_fixture_settings_mark_first_runs():
    for name in SCENARIOS:
        path = FIXTURES / name / "settings.json"
        if name.startswith("setup-"):
            assert not path.exists(), name  # a first run
        else:
            assert load_settings(path).setup_complete, name


@pytest.mark.parametrize("name", SCENARIOS)
def test_window_opens_on_start_only_on_first_run(qapp, started, name):
    ctl, _ = started(name)
    if name.startswith("setup-"):
        assert ctl.main.isVisible() and ctl.main.current_page() == "setup", name
    else:
        assert not ctl.main.isVisible(), name
        assert ctl.assistant.result is None  # not even checked: tray only


def test_confirmed_setup_starts_in_tray_even_if_something_needs_doing(qapp, started):
    ctl, _ = started("setup-remove-key", setup_complete=True)
    assert not ctl.main.isVisible()
    ctl.tray.open_main_requested.emit()  # a tray click still opens the window
    assert ctl.main.isVisible() and ctl.main.current_page() == "home"


def test_notification_button_opens_window_after_tray_only_start(qapp, started):
    from nvidia_guardian.ui.notifications import ACTION_DETAILS

    ctl, _ = started("update-available")
    assert not ctl.main.isVisible() and ctl.notifications.shown
    ctl.notifications.choose(ACTION_DETAILS)
    assert ctl.main.is_showing("update")


# ---- Home ----------------------------------------------------------------------------

def snap(overall="pass", **kw):
    av = kw.pop("available", AvailableInfo(checked_at="2026-12-06T08:00:00-05:00",
                                           update_available=False))
    return Snapshot(status=StatusInfo(**kw), check=CheckResult(overall=overall), available=av)


def test_home_status_line():
    assert home_status_line(snap()) == ("✔", "Ready for anti-cheat games · Driver is up to date")
    upd = AvailableInfo(update_available=True, current_driver="1", available_driver="2",
                        current_kernel="k", available_kernel="k")
    assert home_status_line(snap(available=upd)) == (
        "⚠", "Ready for anti-cheat games · Driver update available")
    assert home_status_line(snap(available=upd), skipped=True) == (
        "✔", "Ready for anti-cheat games · Driver update skipped")
    assert home_status_line(snap(reboot_required=True))[1].endswith(
        "Restart to finish the driver update")
    assert home_status_line(snap("fail")) == (
        "✘", "Not ready for anti-cheat games yet · Driver is up to date")
    assert home_status_line(snap("warn"))[0] == "⚠"
    assert home_status_line(snap(available=None))[1].endswith("Not checked for updates yet")
    assert home_status_line(snap(available=AvailableInfo(error="x")))[1].endswith(
        "Couldn't check for updates")
    assert home_status_line(Snapshot()) == (
        "⚠", "Game compatibility unknown · Not checked for updates yet")


@pytest.mark.parametrize("name, line", [
    ("up-to-date", "✔ Ready for anti-cheat games · Driver is up to date"),
    ("update-available", "⚠ Ready for anti-cheat games · Driver update available"),
    ("reboot-pending", "⚠ Ready for anti-cheat games · Restart to finish the driver update"),
    ("offline", "⚠ Ready for anti-cheat games · Couldn't check for updates"),
    ("cant-verify", "⚠ Ready for anti-cheat games · Couldn't confirm new drivers are genuine"),
])
def test_home_summary_at_the_top(qapp, app_env, name, line):
    ctl, *_ = app_env(name)
    home = ctl.home
    assert home.summary_text() == line
    layout = home.layout()
    assert layout.indexOf(home.summary_label) == 1  # right under the page title


def test_home_has_one_check_button(qapp, app_env):
    from PySide6.QtWidgets import QPushButton

    ctl, _, _, _, _, d = app_env("up-to-date")
    home = ctl.home
    texts = [b.text() for b in home.findChildren(QPushButton)]
    assert texts.count("Check for updates") == 1
    assert "Refresh" not in texts and "Check for updates now" not in texts
    detected = []
    home.detected.connect(detected.append)
    home.check_button.click()
    settle(qapp, ctl)
    assert runs(d) == {"check-update": 1}
    assert wait_until(qapp, lambda: detected)  # the driver is detected again too


# ---- Settings: daily check -------------------------------------------------------------

def test_daily_check_toggle(qapp, app_env):
    ctl, _, _, _, _, d = app_env("up-to-date")
    ctl.open_settings()
    page = ctl.settings_page
    assert page.timer.text() == "Check for driver updates every day"
    assert page.timer.isChecked() and page.timer.isEnabled()
    page.timer.click()
    settle(qapp, ctl)
    assert runs(d) == {"timer-off": 1}
    assert json.loads((d / "status.json").read_text())["check_timer"] == "disabled"
    assert not page.timer.isChecked() and page.timer.isEnabled()
    page.timer.click()
    settle(qapp, ctl)
    assert runs(d) == {"timer-off": 1, "timer-on": 1}
    assert page.timer.isChecked()


def test_daily_check_cancelled_shows_the_real_state(qapp, app_env):
    from nvidia_guardian.ui.pages import CANCELLED

    ctl, _, _, _, _, d = app_env("up-to-date")
    (d / "timer-off.exit").write_text("126\n")
    ctl.open_settings()
    page = ctl.settings_page
    page.timer.click()
    assert not page.timer.isEnabled() and page.timer_note.text() == "Waiting for your password…"
    settle(qapp, ctl)
    assert page.timer.isChecked()  # still on: that's what the system says
    assert page.timer_note.text() == CANCELLED


def test_daily_check_not_installed(qapp, app_env):
    from nvidia_guardian.ui.pages import TIMER_MISSING

    ctl, _, _, _, _, d = app_env("up-to-date")
    st = json.loads((d / "status.json").read_text())
    st["check_timer"] = "not installed"
    (d / "status.json").write_text(json.dumps(st))
    ctl.refresh()
    settle(qapp, ctl)
    ctl.open_settings()
    settle(qapp, ctl)
    page = ctl.settings_page
    assert not page.timer.isEnabled() and page.timer_note.text() == TIMER_MISSING


# ---- Settings: restore ----------------------------------------------------------------

def open_restore(qapp, ctl):
    ctl.open_settings()
    settle(qapp, ctl)
    page = ctl.settings_page
    assert page.restore_card.isVisibleTo(ctl.main)
    page.restore_open_button.click()
    assert page.restore_panel.isVisibleTo(ctl.main)
    assert wait_until(qapp, page.restore_preview.ready)
    return page


def test_restore_needs_confirmation_and_password(qapp, app_env):
    ctl, _, _, _, _, d = app_env("up-to-date")
    page = open_restore(qapp, ctl)
    assert "Anti-cheat games such as Fortnite will stop working" in page.restore_warning.text()
    assert not page.restore_button.isEnabled()
    page.restore_confirm.setChecked(True)
    assert page.restore_button.isEnabled()
    page.restore_fields[0].setText(PW)
    page.restore_fields[1].setText(PW + "x")
    page.restore_button.click()
    assert page.restore_status.text() == "The two passwords don't match."
    assert runs(d) == {}


def test_restore_runs_and_offers_restart(qapp, app_env, tmp_path):
    from nvidia_guardian.diagnostics import setup_file_logging
    from nvidia_guardian.ui.pages import RESTORE_DONE

    log_file = setup_file_logging(tmp_path / "guardian.log")
    try:
        ctl, _, _, _, _, d = app_env("up-to-date")
        page = open_restore(qapp, ctl)
        page.restore_confirm.setChecked(True)
        for f in page.restore_fields:
            f.setText(PW)
        page.restore_button.click()
        assert all(f.text() == "" for f in page.restore_fields)
        settle(qapp, ctl)
        assert runs(d) == {"restore": 1}
        assert page.restore_status.text() == RESTORE_DONE
        assert "“Enroll MOK”" in page.restore_steps.text()  # the akmods key was queued
        assert page.reboot_button.isVisibleTo(ctl.main)
        assert "one-time password received" in page.restore_output.toPlainText()
        texts = visible_page_texts(ctl.main)
        assert [t for t in texts if any(f in t.lower() for f in FORBIDDEN)] == []
        # Back on RPM Fusion: nothing left to restore once the panel is closed.
        page.restore_cancel.click()
        ctl.update_tray()
        assert not page.restore_card.isVisibleTo(ctl.main)
        # The password never reaches the log or the diagnostics.
        assert PW not in log_file.read_text() and PW not in ctl.diagnostics_text()
    finally:
        setup_file_logging(tmp_path / "other.log")  # release the file


def test_restore_without_rpmfusion_says_so(qapp, app_env):
    from nvidia_guardian.uninstall import NO_RPMFUSION_TEXT

    ctl, _, _, _, _, d = app_env("up-to-date")
    (d / "restore.out").write_text("error: enable RPM Fusion nonfree first: "
                                   "https://rpmfusion.org/Configuration\n")
    (d / "restore.exit").write_text("1\n")
    page = open_restore(qapp, ctl)
    page.restore_confirm.setChecked(True)
    for f in page.restore_fields:
        f.setText(PW)
    page.restore_button.click()
    settle(qapp, ctl)
    assert page.restore_status.text() == NO_RPMFUSION_TEXT
    assert page.restore_button.isVisibleTo(ctl.main)


def test_restore_not_offered_without_the_signed_driver(qapp, app_env):
    ctl, *_ = app_env("setup-fresh")
    ctl.open_settings()
    settle(qapp, ctl)
    assert not ctl.settings_page.restore_card.isVisibleTo(ctl.main)


# ---- Settings: fortnite-on-linux -------------------------------------------------------

def test_settings_offers_old_tool_removal_after_takeover(qapp, scenario, app_env):
    ctl, _, _, _, _, d = app_env("setup-already-fortnite")
    page = ctl.settings_page
    ctl.open_settings()
    settle(qapp, ctl)
    assert not page.old_tool_card.isVisibleTo(ctl.main)  # not taken over yet
    apply_effects(str(d), "adopt")
    ctl.refresh()
    settle(qapp, ctl)
    assert page.old_tool_card.isVisibleTo(ctl.main)
    page.old_tool_button.click()
    settle(qapp, ctl)
    assert runs(d) == {"adopt": 1, "remove-old-tool": 1}
    assert page.old_tool_status.text() == "fortnite-on-linux was removed."
    assert not page.old_tool_button.isEnabled()


# ---- diagnostics ----------------------------------------------------------------------

def test_copy_diagnostics(qapp, app_env, tmp_path):
    from PySide6.QtGui import QGuiApplication

    from nvidia_guardian.diagnostics import setup_file_logging

    setup_file_logging(tmp_path / "guardian.log")
    try:
        ctl, _, _, _, _, d = app_env("update-available")
        logging.getLogger("nvidia_guardian").info("a line for the diagnostics")
        ctl.start_update()
        settle(qapp, ctl)
        ctl.open_settings()
        ctl.settings_page.diag_button.click()
        text = QGuiApplication.clipboard().text()
        assert ctl.settings_page.diag_status.text() == "Copied to the clipboard."
        for part in ("=== signed-nvidia status --json ===", '"loaded_driver"',
                     "=== signed-nvidia check --json ===", '"overall"',
                     "=== available.json (last update check) ===", '"available_driver"',
                     "=== Last driver update (this session) ===", "a line for the diagnostics",
                     "FAKE BACKEND"):
            assert part in text, part
        update_out = (d / "update.out").read_text().splitlines()
        assert any(line in text for line in update_out if line and not line.startswith("@@"))
    finally:
        setup_file_logging(tmp_path / "other.log")


def test_rotating_log(tmp_path):
    from nvidia_guardian import diagnostics as dg

    path = dg.setup_file_logging(tmp_path / "state" / "guardian.log")
    try:
        handler = dg._file_handler
        assert handler.maxBytes == dg.LOG_MAX_BYTES and handler.backupCount == dg.LOG_BACKUPS
        logging.getLogger("nvidia_guardian").warning("hello log")
        handler.flush()
        assert "hello log" in path.read_text()
        assert dg.current_log_path() == path
    finally:
        dg.setup_file_logging(tmp_path / "other.log")


def test_default_log_path_follows_xdg(monkeypatch, tmp_path):
    from nvidia_guardian.diagnostics import default_log_path

    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    assert default_log_path() == tmp_path / "nv-guardian" / "guardian.log"


# ---- Game compatibility wording -------------------------------------------------------

def test_compatibility_names_are_plain_and_details_technical(qapp):
    from nvidia_guardian.ui.pages import CompatibilityPage

    page = CompatibilityPage()
    page.show_check(CheckResult(overall="pass", items=[
        CheckItem("kexec", "pass", "kexec disabled"),
        CheckItem("bpf_lsm", "pass", "BPF LSM active"),
        CheckItem("lockdown", "pass", "Kernel lockdown: [integrity]"),
    ]))
    shown = " ".join(page.lines())
    for word in ("Kernel replacement", "Linux security features", "kexec", "BPF", "lockdown"):
        assert word.lower() not in shown.lower(), word
    assert "Running system can't be swapped out" in shown
    assert "Security monitoring for anti-cheat" in shown
    details = page.details.toPlainText()
    assert "kexec_load_disabled" in details and "BPF LSM" in details and "[bpf_lsm]" in details


# ---- colours --------------------------------------------------------------------------

def _luminance(hex_colour: str) -> float:
    def channel(c: int) -> float:
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def _contrast(a: str, b: str) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


@pytest.mark.parametrize("window", ["#ffffff", "#eff0f1", "#202326", "#2a2e32", "#141618"])
def test_status_colours_readable_on_light_and_dark_themes(qapp, window):
    from PySide6.QtGui import QColor, QPalette

    from nvidia_guardian.ui.resources import STATUS_SHADES, is_dark_theme, status_colour

    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor(window))
    assert is_dark_theme(pal) == (QColor(window).lightness() < 128)
    for status in STATUS_SHADES:
        assert _contrast(status_colour(status, pal), window) >= 3.0, (status, window)


def test_no_hard_coded_colours_in_pages():
    """Only resources.py picks colours (theme-aware); qr.py must be black on white."""
    ui = Path(__file__).resolve().parent.parent / "nvidia_guardian" / "ui"
    colour = re.compile(r"#[0-9a-fA-F]{6}\b|\b(white|black|gray|grey)\b\s*[;\"')]")
    bad = []
    for path in ui.glob("*.py"):
        if path.name in ("resources.py", "qr.py"):
            continue
        for n, line in enumerate(path.read_text().splitlines(), 1):
            if colour.search(line):
                bad.append(f"{path.name}:{n}: {line.strip()}")
    assert bad == []
