# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Restarted into the driver's kernel, but the NVIDIA module isn't loaded: a
problem on real hardware, expected on a test machine without a card. Neither
may ask for yet another restart."""

import json

import pytest
from PySide6.QtWidgets import QLabel
from test_setup import click, facts_from, open_at, setup_env  # noqa: F401

from conftest import wait_until
from nvidia_guardian.models import CheckItem
from nvidia_guardian.settings import load_settings
from nvidia_guardian.setup_stage import (
    CAUSE_DRIVER,
    CAUSE_KEY,
    CAUSE_OTHER_DRIVER,
    STAGE_DONE,
    STAGE_DRIVER_PROBLEM,
    STAGE_ENROLL,
    STAGE_FINISH,
    STAGE_FIRMWARE,
    STAGE_INSTALL_REBOOT,
    derive_stage,
)
from nvidia_guardian.snapshot import (
    DRIVER_NOT_RUNNING,
    MARK_FAIL,
    Snapshot,
    home_status_line,
    setup_problems,
)

REAL, TEST = "setup-driver-not-started", "setup-test-no-gpu-restarted"


def page_text(a):
    return "\n".join(w.text() for w in a.page.findChildren(QLabel))


@pytest.mark.parametrize("name,stage", [(REAL, STAGE_DRIVER_PROBLEM), (TEST, STAGE_FINISH)])
@pytest.mark.parametrize("mismatch", [True, False])
@pytest.mark.parametrize("pending", [None, "620.85.02"])
def test_no_restart_unless_one_is_pending(name, stage, mismatch, pending):
    f = facts_from(name)
    f.status.driver_library_mismatch = mismatch
    f.status.flatpak_sync_pending = pending
    assert derive_stage(f, switched_here=True).stage == stage
    f.status.reboot_required = True
    assert derive_stage(f, switched_here=True).stage == STAGE_INSTALL_REBOOT


def test_causes_follow_what_is_known():
    f = facts_from(REAL)
    assert derive_stage(f).problems == [CAUSE_KEY, CAUSE_DRIVER]
    f.check.items = [CheckItem("gpu_blacklist", "fail", "nouveau loaded")]
    assert derive_stage(f).problems == [CAUSE_OTHER_DRIVER]


def test_key_gone_or_secure_boot_off_go_to_their_own_steps():
    f = facts_from(REAL)
    f.status.ublue_key_enrolled = False
    r = derive_stage(f)
    assert r.stage == STAGE_ENROLL and r.key_lost
    f = facts_from(REAL)
    f.check.items = [CheckItem("secure_boot", "fail", "off")]
    assert derive_stage(f).stage == STAGE_FIRMWARE


@pytest.mark.parametrize("name", [REAL, TEST])
def test_started_with_another_kernel(name):
    f = facts_from(name)
    f.status.running_kernel = "7.2.1-200.fc45.x86_64"
    r = derive_stage(f)
    assert (r.stage, r.other_kernel) == (STAGE_DRIVER_PROBLEM, "7.3.6-300.fc45.x86_64")


def test_test_mode_with_a_card_is_still_a_problem():
    f = facts_from(TEST)
    f.status.nvidia_gpu = True
    assert derive_stage(f).stage == STAGE_DRIVER_PROBLEM


def test_home_and_tray_say_so_only_on_real_hardware():
    f = facts_from(REAL)
    snap = Snapshot(status=f.status, check=f.check)
    assert DRIVER_NOT_RUNNING in setup_problems(snap)
    mark, text = home_status_line(snap)
    assert mark == MARK_FAIL and "didn't start" in text and "Ready" not in text
    f = facts_from(TEST)
    assert setup_problems(Snapshot(status=f.status, check=f.check)) == []


def test_problem_page(qapp, setup_env):  # noqa: F811
    ctl, _, d = setup_env(REAL)
    ctl.settings.switched_here = True
    a = open_at(qapp, ctl, STAGE_DRIVER_PROBLEM)
    assert a.page.title_label.text() == "The NVIDIA driver didn't start"
    assert "Secure Boot" in page_text(a) and "security key" in page_text(a)
    assert "reboot" not in a.page.buttons
    click(qapp, a, "diagnostics")
    assert "Copied" in a.status_text()
    text = qapp.clipboard().text()
    assert "status --json" in text and '"loaded_driver": null' in text
    click(qapp, a, "recheck")
    assert wait_until(qapp, lambda: a.page_name == STAGE_DRIVER_PROBLEM)
    assert not (d / ".fake-runs.json").exists()


def test_other_kernel_page_names_it_and_offers_the_restart(qapp, setup_env):  # noqa: F811
    ctl, _, d = setup_env(REAL)
    st = json.loads((d / "status.json").read_text())
    st["running_kernel"] = "7.2.1-200.fc45.x86_64"
    (d / "status.json").write_text(json.dumps(st))
    a = open_at(qapp, ctl, STAGE_DRIVER_PROBLEM)
    assert "7.3.6-300.fc45.x86_64" in page_text(a) and "reboot" in a.page.buttons


@pytest.mark.parametrize("daily,action,timer", [
    (True, "adopt", "enabled"), (False, "adopt-no-timer", "disabled")])
def test_test_mode_reaches_done(qapp, setup_env, tmp_path, daily, action, timer):  # noqa: F811
    ctl, _, d = setup_env(TEST)
    ctl.settings.switched_here = True
    a = open_at(qapp, ctl, STAGE_FINISH)
    # Nothing untrue: the driver isn't running here.
    assert "isn't running" in page_text(a) and "ready for" not in page_text(a).lower()
    assert a.timer_box.isChecked()
    a.timer_box.setChecked(daily)
    click(qapp, a, "continue")
    assert wait_until(qapp, lambda: not a.is_visible())
    assert load_settings(tmp_path / "settings.json").setup_complete
    assert json.loads((d / ".fake-runs.json").read_text()) == {action: 1}
    assert json.loads((d / "status.json").read_text())["check_timer"] == timer
    assert derive_stage(facts_from(TEST), setup_complete=True).stage == STAGE_DONE
