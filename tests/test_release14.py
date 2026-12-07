# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""What CrowOfTheNorth's VM test of release 13 found in the app."""

import sys

import pytest

from conftest import wait_until
from nv_guardian.backend import Command
from nv_guardian.settings import load_settings
from nv_guardian.setup_stage import STAGE_DONE, STAGE_REMOVE_KEY, STAGE_REMOVE_REBOOT
from nv_guardian.snapshot import Snapshot
from nv_guardian.ui.main_window import PAGE_SETUP, PAGE_UNINSTALL
from nv_guardian.ui.processes import ActionRunner
from nv_guardian.ui.uninstall_page import LOOKING_TEXT
from nv_guardian.uninstall import RPMFUSION_OFF_TEXT
from test_controller import app_env  # noqa: F401  (a fixture)
from test_phase4 import started  # noqa: F401  (a fixture)
from test_phase4b import PW, change_status, open_uninstall, settle

LINK = 'href="https://rpmfusion.org/Configuration"'


def selected(page):
    return [b for b in (page.rpmfusion, page.nouveau) if b.isChecked()]


def fail_uninstall(qapp, ctl, d):
    """Nouveau, and the driver step fails."""
    (d / "restore-nouveau.exit").write_text("1\n")
    page = open_uninstall(qapp, ctl)
    page.nouveau.click()
    page.continue_button.click()
    page.uninstall_button.click()
    assert wait_until(qapp, lambda: page.retry_button.isVisibleTo(ctl.main))
    settle(qapp, ctl)
    return page


@pytest.mark.parametrize("way", ["button", "settings", "menu", "home"])
def test_after_a_failure_every_way_back_starts_at_the_choices(qapp, started, way):  # noqa: F811
    ctl, d = started("uninstall")
    page = fail_uninstall(qapp, ctl, d)
    if way == "button":
        assert page.change_button.text() == "Change my choice"
        page.change_button.click()
    elif way == "settings":
        open_uninstall(qapp, ctl)
    else:
        if way == "home":
            page.run_home_button.click()
        ctl.open_uninstall()
    settle(qapp, ctl)
    assert ctl.main.current_page() == PAGE_UNINSTALL and page.current_part() == "choose"
    assert selected(page) == [page.rpmfusion]  # the recommended one again, not the last choice
    assert page.output.toPlainText() == ""
    # The new choice is the one that runs.
    for f in page.password_fields:
        f.setText(PW)
    page.continue_button.click()
    page.uninstall_button.click()
    assert wait_until(qapp, lambda: page.current_part() == "done")


def test_a_running_uninstall_stays_on_the_screen(qapp, started):  # noqa: F811
    ctl, _ = started("uninstall")
    page = open_uninstall(qapp, ctl)
    page.nouveau.click()
    page.continue_button.click()
    page.uninstall_button.click()
    ctl.open_uninstall()
    assert page.current_part() == "running" and page.change_button.isHidden()
    assert wait_until(qapp, lambda: page.current_part() == "done")
    ctl.open_uninstall()
    assert page.current_part() == "done"


def test_the_blue_screen_isnt_forgotten_by_a_second_try(qapp, started):  # noqa: F811
    """The first try queued RPM Fusion's key and failed later; the second finds it queued."""
    ctl, d = started("uninstall")
    (d / "purge.exit").write_text("1\n")
    for again in (False, True):
        page = open_uninstall(qapp, ctl)
        for f in page.password_fields:
            f.setText(PW)
        page.continue_button.click()
        page.uninstall_button.click()
        if not again:
            assert wait_until(qapp, lambda: page.retry_button.isVisibleTo(ctl.main))
            settle(qapp, ctl)
            (d / "purge.exit").write_text("0\n")
            (d / "restore.out").write_text("RPM Fusion's driver is there already\n")
    assert wait_until(qapp, lambda: page.current_part() == "done")
    assert "Enroll MOK" in page.blue_steps.text()


@pytest.mark.parametrize("gpu", [True, False])
def test_nothing_is_selected_before_its_known(qapp, started, monkeypatch, gpu):  # noqa: F811
    ctl, d = started("uninstall")
    change_status(d, nvidia_gpu=gpu)
    monkeypatch.setattr(ctl, "refresh", lambda: None)  # the status takes its time
    ctl.open_uninstall()
    page = ctl.uninstall_page
    assert selected(page) == [] and not page.continue_button.isEnabled()
    assert not page.rpmfusion.isEnabled() and not page.nouveau.isEnabled()
    assert page.choose_status.text() == LOOKING_TEXT and "recommended" not in page.rpmfusion.text()
    ctl.loader.load()
    settle(qapp, ctl)
    want, other = (page.rpmfusion, page.nouveau) if gpu else (page.nouveau, page.rpmfusion)
    assert selected(page) == [want] and page.continue_button.isEnabled()
    assert "recommended" in want.text() and "recommended" not in other.text()
    assert page.choose_status.isHidden()


def test_status_unreadable_still_lets_the_user_choose(started):  # noqa: F811
    ctl, _ = started("uninstall")
    ctl.open_uninstall()
    ctl.on_snapshot(Snapshot())
    page = ctl.uninstall_page
    assert selected(page) == [] and not page.continue_button.isEnabled()
    page.nouveau.click()
    assert page.continue_button.isEnabled()


def test_rpmfusion_off_is_greyed_out(qapp, started):  # noqa: F811
    ctl, d = started("uninstall-no-rpmfusion")
    page = open_uninstall(qapp, ctl)
    assert not page.rpmfusion.isEnabled() and not page.rpmfusion_off.isHidden()
    assert page.rpmfusion_off.text() == RPMFUSION_OFF_TEXT and LINK in RPMFUSION_OFF_TEXT
    assert page.rpmfusion_off.openExternalLinks() and page.run_status.openExternalLinks()
    # With an NVIDIA card, the slow driver is never picked for the user.
    assert selected(page) == [] and not page.continue_button.isEnabled()
    page.nouveau.click()
    assert page.continue_button.isEnabled() and page.password_box.isHidden()
    s = ctl.settings_page
    ctl.open_settings()
    settle(qapp, ctl)
    assert not s.restore_open_button.isEnabled() and not s.rpmfusion_off.isHidden()
    change_status(d, rpmfusion_enabled=True)
    ctl.open_settings()
    settle(qapp, ctl)
    assert s.restore_open_button.isEnabled() and s.rpmfusion_off.isHidden()
    open_uninstall(qapp, ctl)
    assert selected(page) == [page.rpmfusion] and page.rpmfusion_off.isHidden()


# ---- opening again after a restart ---------------------------------------------------

def test_restart_from_setup_opens_the_window_again(qapp, started):  # noqa: F811
    """Setup was confirmed long ago, and autostart is off."""
    ctl, d = started("setup-remove-key", setup_complete=True)
    assert not ctl.main.isVisible()  # an ordinary start: tray only
    ctl.open_setup()
    settle(qapp, ctl)
    assert ctl.assistant.page_name == STAGE_REMOVE_KEY and not ctl.settings.resume_setup
    for f in ctl.assistant.password_fields:
        f.setText(PW)
    ctl.assistant.page.buttons["continue"].click()
    assert wait_until(qapp, lambda: ctl.assistant.page_name == STAGE_REMOVE_REBOOT)
    assert load_settings(d / "settings.json").resume_setup  # even if it's restarted from the menu
    assert not ctl.autostart_on()
    ctl.assistant._come_back()  # "Restart now", without the fake restart
    s = load_settings(d / "settings.json")
    assert ctl.autostart_on() and s.resume_setup and s.autostart_for_setup


@pytest.mark.parametrize("scenario_, stage", [("up-to-date", STAGE_DONE), ("setup-remove-key", STAGE_REMOVE_KEY)])
def test_start_after_that_restart(qapp, started, scenario_, stage):  # noqa: F811
    ctl, d = started(scenario_, setup_complete=True, resume_setup=True, autostart_for_setup=True)
    assert wait_until(qapp, lambda: ctl.main.is_showing(PAGE_SETUP))
    assert ctl.assistant.page_name == stage
    s = load_settings(d / "settings.json")
    assert not s.resume_setup and not s.autostart_for_setup and not ctl.autostart_on()


def test_ordinary_start_stays_in_the_tray(started):  # noqa: F811
    ctl, _ = started("up-to-date", setup_complete=True)
    assert not ctl.main.isVisible()


# ---- Home, notifications, details ---------------------------------------------------------

@pytest.mark.parametrize("failing, label", [(["foreign_mok"], "Remove the key"),
                                            (["foreign_mok", "kargs"], "Finish setup"), ([], "")])
def test_home_offers_the_fix(qapp, app_env, failing, label):  # noqa: F811
    import json

    ctl, *_, d = app_env("up-to-date")
    ck = json.loads((d / "check.json").read_text())
    for item in ck["checks"]:
        if item["id"] in failing:
            item["status"] = "fail"
    ck["overall"] = "fail" if failing else ck["overall"]
    (d / "check.json").write_text(json.dumps(ck))
    ctl.refresh()
    ctl.open_home()
    button = ctl.home.fix_button
    assert wait_until(qapp, lambda: button.text() == label) and button.isHidden() == (not label)
    if label:
        button.click()
        assert ctl.main.is_showing(PAGE_SETUP)


def test_repair_has_one_count(qapp, app_env):  # noqa: F811
    ctl, _, _, page, _, _ = app_env("update-interrupted")
    labels = []
    ctl.runner.progress.connect(lambda _p: labels.append(page._progress_box.step_label.text()))
    ctl.home.repair_button.click()
    assert wait_until(qapp, lambda: not ctl.busy())
    details = [line for line in page.output_text().splitlines() if line.startswith("[") and "/" in line[:6]]
    assert details[0].startswith("[1/12]") and details[1].startswith("[2/12]") and details[-1].startswith("[12/12]")
    assert labels[1].startswith("Step 2 of 12")
    assert page._progress_box.step_label.text() == "Finished."


def test_old_repair_notification_starts_nothing(qapp, app_env):  # noqa: F811
    ctl, _, notes, _, _, d = app_env("update-interrupted")
    change_status(d, recovery=None)
    ctl.refresh()
    assert wait_until(qapp, lambda: ctl.home.recovery_card.isHidden())
    notes.actions[0][3]()
    assert not ctl.busy()


def test_terminal_colors_are_left_out(qapp):
    runner, lines = ActionRunner(), []
    runner.output.connect(lines.append)
    code = r"print('\x1b[1;34mINFO:\x1b[0m key [ok]\x1b[K'); print('\x1b]0;title\x07plain [1;2] text')"
    runner.run("x", Command(sys.executable, ("-c", code)))
    assert wait_until(qapp, lambda: not runner.is_running())
    assert lines == ["INFO: key [ok]", "plain [1;2] text"]
