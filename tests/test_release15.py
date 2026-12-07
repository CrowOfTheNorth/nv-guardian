# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Release 15: what the first setup on real hardware found."""

import json

import pytest

from conftest import wait_until
from nv_guardian import driver_info
from nv_guardian.models import DriverVersionInfo, StatusInfo
from nv_guardian.settings import autostart_enabled, load_settings, set_autostart
from nv_guardian.setup_stage import (
    STAGE_FINISH,
    STAGE_FIRMWARE,
    STAGE_INSTALL,
    STAGE_INSTALL_REBOOT,
    STAGE_KARGS,
    STAGE_KARGS_REBOOT,
)
from nv_guardian.snapshot import DRIVER_NOT_INSTALLED, TRAY_OK, TRAY_WARNING
from nv_guardian.ui.home_page import HomePage
from nv_guardian.ui.main_window import PAGE_SETUP
from test_phase4 import app_env, make_app, runs, settle  # noqa: F401
from test_setup import click, open_at, setup_env  # noqa: F401


@pytest.fixture
def old_settings(qapp, scenario):
    """A scenario with the settings of an earlier install: setup was complete."""
    made = []

    def make(name, **settings):
        d = scenario(name)
        (d / "settings.json").write_text(json.dumps(settings))
        made.append(make_app(qapp, d))
        return made[-1], d

    yield make
    for ctl in made:
        ctl.stop()
        ctl.main.close()


def through_setup(qapp, ctl):
    """From "System check" to the last page; returns the assistant there."""
    a = open_at(qapp, ctl, "checked")
    click(qapp, a, "continue", "intro")
    click(qapp, a, "continue", STAGE_KARGS)
    click(qapp, a, "apply", STAGE_KARGS_REBOOT)
    click(qapp, a, "reboot", STAGE_INSTALL)
    click(qapp, a, "install", STAGE_INSTALL_REBOOT)
    click(qapp, a, "reboot", STAGE_FINISH)
    return a


# ---- 1 to 3: exit code 20 means "restart to finish", and the window comes back ------------

def test_exit_20_leads_to_the_restart_page(qapp, setup_env, tmp_path):  # noqa: F811
    ctl, _, d = setup_env("setup-from-nouveau")
    entry = tmp_path / "autostart" / "nv-guardian.desktop"
    a = open_at(qapp, ctl, "checked")
    click(qapp, a, "continue", "intro")
    click(qapp, a, "continue", STAGE_KARGS)
    assert not autostart_enabled(entry)
    click(qapp, a, "apply", STAGE_KARGS_REBOOT)
    # However the user restarts, the window opens again.
    assert autostart_enabled(entry) and load_settings(tmp_path / "settings.json").resume_setup
    # Later, and back: still the restart, although the running system looks unchanged.
    click(qapp, a, "later")
    open_at(qapp, ctl, STAGE_KARGS_REBOOT)
    assert runs(d) == {"kargs": 1}
    click(qapp, a, "reboot", STAGE_INSTALL)  # a new start: the state counts again
    click(qapp, a, "install", STAGE_INSTALL_REBOOT)
    assert a.page.title_label.text() == "Restart to start using the new driver"
    a.recheck()
    assert wait_until(qapp, lambda: a.page_name == STAGE_INSTALL_REBOOT)
    click(qapp, a, "reboot", STAGE_FINISH)


def test_firmware_page_comes_back_too(qapp, setup_env, tmp_path):  # noqa: F811
    ctl, *_ = setup_env("setup-firmware")
    open_at(qapp, ctl, STAGE_FIRMWARE)
    assert autostart_enabled(tmp_path / "autostart" / "nv-guardian.desktop")


# ---- 7 and 9: what's on after a fresh setup ----------------------------------------------

@pytest.mark.parametrize("settings", [{}, {"setup_complete": True, "switched_here": True}])
def test_fresh_setup_turns_everything_on(qapp, old_settings, settings):
    """Also with the settings of an earlier install, which said that setup was complete."""
    ctl, d = old_settings("setup-from-nouveau", **settings)
    a = through_setup(qapp, ctl)
    assert a.autostart_box.isChecked() and a.timer_box.isChecked()
    click(qapp, a, "continue")
    assert wait_until(qapp, lambda: runs(d).get("check-update") == 1)
    settle(qapp, ctl)
    assert runs(d)["adopt"] == 1 and ctl.settings.setup_complete
    ctl.open_settings()
    settle(qapp, ctl)
    page = ctl.settings_page
    assert page.autostart.isChecked() and ctl.autostart_on()
    assert page.timer.isChecked() and json.loads((d / "status.json").read_text())["check_timer"] == "enabled"
    # The first check ran by itself: a result, and no red dot.
    assert ctl.snapshot.available is not None and ctl.current_tray_state().kind == TRAY_OK


def test_first_check_is_quiet(qapp, setup_env):  # noqa: F811
    ctl, messages, d = setup_env("setup-from-nouveau")
    click(qapp, through_setup(qapp, ctl), "continue")
    assert wait_until(qapp, lambda: runs(d).get("check-update") == 1)
    settle(qapp, ctl)
    assert not any("No driver update" in m for m in messages)
    ctl.check_now()  # one that the user starts still answers
    settle(qapp, ctl)
    assert wait_until(qapp, lambda: any("No driver update" in m for m in messages))


def test_checkbox_follows_the_real_entry(qapp, app_env, tmp_path):  # noqa: F811
    ctl, *_ = app_env("up-to-date")
    ctl.open_settings()
    for on in (True, False):
        set_autostart(on, ctl._autostart_file)
        ctl.refresh()
        assert wait_until(qapp, lambda: ctl.settings_page.autostart.isChecked() == on)
    f = tmp_path / "x.desktop"
    set_autostart(True, f)
    assert autostart_enabled(f)
    f.write_text(f.read_text() + "Hidden=true\n")  # turned off in the desktop's settings
    assert not autostart_enabled(f)


# ---- 5: Home before anything is set up --------------------------------------------------

def test_home_says_the_driver_is_missing(qapp, app_env):  # noqa: F811
    ctl, *_ = app_env("setup-from-nouveau")
    ctl.open_home()
    settle(qapp, ctl)
    state = ctl.current_tray_state()
    assert state.kind == TRAY_WARNING and state.details[0] == DRIVER_NOT_INSTALLED
    assert ctl.home.summary_text().endswith("The NVIDIA driver isn't installed")
    assert ctl.home.fix_button.text() == "Set up"
    ctl.home.fix_button.click()
    assert ctl.main.is_showing(PAGE_SETUP)


def test_nouveau_has_a_name(qapp, fake_machine):
    assert not driver_info.detect(lambda _a: "").basic_driver
    driver_info.SYS_MODULE_NOUVEAU.mkdir()
    assert driver_info.detect(lambda _a: "").basic_driver
    driver_info.SYS_MODULE_VERSION.write_text("620.85.02\n")
    assert not driver_info.detect(lambda _a: "").basic_driver
    page = HomePage(detect_fn=lambda: None)
    page._on_detected(DriverVersionInfo("RTX", "unknown", basic_driver=True))
    assert page.driver_label.text() == "Loaded driver: nouveau (Fedora's basic driver)"


# ---- 6: Game compatibility ---------------------------------------------------------------

def test_check_again_gives_feedback(qapp, app_env):  # noqa: F811
    ctl, *_ = app_env("up-to-date")
    ctl.open_readiness()
    settle(qapp, ctl)
    page = ctl.compat
    assert page.setup_button.isHidden() and page.setup_note.isHidden()
    assert ("pass", "No RPM Fusion driver installed") in page._rows
    page.recheck_button.click()
    assert wait_until(qapp, lambda: page.checked_label.text().startswith("Checked at "))
    assert page.recheck_button.isEnabled()
    # The fake backend answers at once; a real check takes a moment.
    page.recheck_requested.disconnect()
    page.recheck_button.click()
    assert page.checked_label.text() == "Checking…" and not page.recheck_button.isEnabled()
    page.checked(False)
    assert page.checked_label.text() == "The check didn't work." and page.recheck_button.isEnabled()


def test_setup_button_stays_for_problems(qapp, app_env):  # noqa: F811
    ctl, *_ = app_env("setup-incomplete")
    ctl.open_readiness()
    settle(qapp, ctl)
    assert not ctl.compat.setup_button.isHidden()


# ---- 10: going back to RPM Fusion only if that's where the user came from -----------------

@pytest.mark.parametrize("replaced, offered", [("none", False), ("rpmfusion", True), (None, True)])
def test_restore_only_if_rpmfusion_was_replaced(qapp, app_env, replaced, offered):  # noqa: F811
    ctl, *_, d = app_env("up-to-date")
    st = json.loads((d / "status.json").read_text())
    st["replaced_driver"] = replaced
    (d / "status.json").write_text(json.dumps(st))
    ctl.open_settings()
    assert wait_until(qapp, lambda: ctl.snapshot.status.replaced_driver == replaced)
    settle(qapp, ctl)
    assert ctl.settings_page.restore_card.isHidden() == (not offered)
    assert StatusInfo.from_dict(st).replaced_driver == replaced
