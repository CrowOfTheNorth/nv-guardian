# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Home on a test computer without a card, the "in your system tray" message,
and the uninstall preview of what else goes with the driver."""

import json

import pytest
from test_controller import FORBIDDEN, visible_page_texts
from test_phase4 import PW, runs, started  # noqa: F401 (started is a fixture)
from test_phase4b import open_uninstall
from test_setup import facts_from

from nvidia_guardian.backend import RealBackend
from nvidia_guardian.driver_info import UNKNOWN_GPU
from nvidia_guardian.models import AvailableInfo, DriverVersionInfo
from nvidia_guardian.snapshot import (
    MARK_OK,
    MARK_WARN,
    Snapshot,
    derive_tray_state,
    home_status_line,
)
from nvidia_guardian.ui import preview_card as pc
from nvidia_guardian.uninstall import DRIVER_NOUVEAU, DRIVER_RPMFUSION, Preview, Program

TEST = "setup-test-no-gpu-restarted"


# ---- a test computer without a card -------------------------------------------------------------

def up_to_date_snap(name=TEST, **changes):
    f = facts_from(name)
    for k, v in changes.items():
        setattr(f.status, k, v)
    return Snapshot(status=f.status, check=f.check, available=AvailableInfo(
        checked_at="2026-12-06T08:00:00-05:00", update_available=False))


def test_test_computer_never_claims_ready_or_up_to_date():
    assert home_status_line(up_to_date_snap()) == (
        MARK_WARN, "Test computer without an NVIDIA card · The driver is installed but not running")
    assert "isn't installed" in home_status_line(up_to_date_snap(installed_signer=None))[1]
    assert "Restart to finish" in home_status_line(up_to_date_snap(reboot_required=True))[1]
    assert "installed but not running" in derive_tray_state(up_to_date_snap()).tooltip("x")


@pytest.mark.parametrize("changes", [
    {"test_no_gpu": False, "nvidia_gpu": True, "loaded_driver": "620.85.02"},
    {"nvidia_gpu": True, "loaded_driver": "620.85.02"}])  # test mode left on, with a real card
def test_a_running_driver_is_reported_as_usual(changes):
    assert home_status_line(up_to_date_snap(**changes)) == (
        MARK_OK, "Ready for anti-cheat games · Driver is up to date")


@pytest.mark.parametrize("detected_first", [True, False])
def test_home_page_claims_no_card(qapp, detected_first):
    from nvidia_guardian.ui.home_page import HomePage

    page, snap = HomePage(detect_fn=lambda: None), up_to_date_snap()
    steps = [lambda: page._on_detected(DriverVersionInfo(UNKNOWN_GPU, "unknown")),
             lambda: page.show_snapshot(snap, derive_tray_state(snap))]
    for step in steps if detected_first else reversed(steps):
        step()
    assert page.gpu_label.text() == "Graphics card: no NVIDIA card (test computer)"
    assert page.driver_label.text() == "Installed driver: 620.85.02 (not running)"
    assert "Driver signed by: Universal Blue" in page.details_label.text()


def test_other_pages_on_a_test_computer(qapp, started):  # noqa: F811
    ctl, _ = started(TEST)
    ctl.open_readiness()
    text = ctl.compat.summary.text()
    assert "test computer" in text and "Ready" not in text
    ctl._on_detected(DriverVersionInfo(UNKNOWN_GPU, "unknown"))
    assert ctl.gpu == ""  # the update page then leaves the line out


# ---- "NV Guardian is in your system tray" -------------------------------------------------------

def tray_messages(ctl):
    said = []
    ctl.message.connect(lambda _t, b: said.append(b) if "system tray" in b else None)
    return said


@pytest.mark.parametrize("hide", ["close", "showMinimized"])
def test_tray_message_at_once_when_the_window_is_gone(qapp, started, hide):  # noqa: F811
    ctl, _ = started("up-to-date")
    said = tray_messages(ctl)
    ctl.open_home()
    getattr(ctl.main, hide)()
    ctl._on_setup_completed()
    assert len(said) == 1


def test_no_tray_message_when_quitting(qapp, started):  # noqa: F811
    ctl, _ = started("up-to-date")
    said = tray_messages(ctl)
    ctl.open_home()
    ctl._on_setup_completed()
    ctl.stop()
    ctl.main.close()
    assert said == []


# ---- the uninstall preview ----------------------------------------------------------------------

def to_summary(qapp, ctl, driver=DRIVER_NOUVEAU):
    page = open_uninstall(qapp, ctl)
    (page.nouveau if driver == DRIVER_NOUVEAU else page.rpmfusion).setChecked(True)
    for f in page.password_fields:
        f.setText(PW)
    page.continue_button.click()
    assert page.current_part() == "summary"
    return page


def test_preview_command_is_read_only_and_needs_no_password(tmp_path):
    b = RealBackend(tmp_path / "signed-nvidia", tmp_path / "helper")
    for to in (DRIVER_NOUVEAU, DRIVER_RPMFUSION):
        cmd = b.read_command(f"restore-preview-{to}")
        assert cmd.program == str(tmp_path / "signed-nvidia")
        assert cmd.args == ("restore-preview", "--to", to, "--json")


def test_preview_lists_what_goes_too(qapp, started):  # noqa: F811
    ctl, d = started("uninstall")
    page = to_summary(qapp, ctl)
    text = page.preview_card.label.text()
    assert text.startswith("These 4 programs need the NVIDIA driver and will be removed too:")
    assert "• NVIDIA Container Toolkit (nvidia-container-toolkit)" in text
    assert text.endswith(pc.PREVIEW_DECIDE.format(button="Back"))
    assert page.uninstall_button.isEnabled() and runs(d) == {}
    assert [t for t in visible_page_texts(ctl.main) if any(f in t.lower() for f in FORBIDDEN)] == []
    # Back, and the other driver: its own list.
    page.back_button.click()
    page.rpmfusion.setChecked(True)
    page.continue_button.click()
    text = page.preview_card.label.text()
    assert text.startswith(pc.PREVIEW_MAYBE) and "will be removed too" not in text
    assert "cuda-nvcc" in text and "gpu-monitor" in text and "container" not in text


@pytest.mark.parametrize("answer", [
    None, "garbage", '{"to": "nouveau", "ok": false, "removed": [], "may_be_removed": []}',
    '{"to": "rpmfusion", "ok": true, "removed": [], "may_be_removed": []}',
    '{"to": "nouveau", "ok": true, "removed": [{}], "may_be_removed": []}',
    '{"to": "nouveau", "ok": true}'])
def test_unknown_never_looks_like_nothing(qapp, started, answer):  # noqa: F811
    ctl, d = started("uninstall")
    f = d / "restore-preview-nouveau.json"
    f.unlink() if answer is None else f.write_text(answer)
    page = to_summary(qapp, ctl)
    assert page.preview_card.label.text() == pc.PREVIEW_FAILED
    assert page.uninstall_button.isEnabled()  # a broken check must not trap anyone


def test_nothing_else_goes(qapp, started):  # noqa: F811
    ctl, d = started("uninstall")
    (d / "restore-preview-nouveau.json").write_text(json.dumps(
        {"to": "nouveau", "ok": True, "removed": [], "may_be_removed": [], "error": None}))
    page = to_summary(qapp, ctl)
    assert page.preview_card.label.text() == pc.PREVIEW_NONE
    assert not page.preview_card.more_button.isVisibleTo(ctl.main)


def test_uninstall_waits_for_the_preview(qapp, started, monkeypatch):  # noqa: F811
    ctl, _ = started("uninstall")
    monkeypatch.setattr(ctl._preview_loader, "load_for", lambda driver: None)  # no answer yet
    page = to_summary(qapp, ctl)
    assert page.preview_card.label.text() == pc.PREVIEW_CHECKING
    assert not page.uninstall_button.isEnabled()
    ctl._on_removal_preview(Preview(DRIVER_RPMFUSION, True))  # for an earlier choice
    assert not page.uninstall_button.isEnabled()
    assert ctl._preview_timer.isActive()
    ctl._preview_timed_out()
    assert page.preview_card.label.text() == pc.PREVIEW_FAILED and page.uninstall_button.isEnabled()


def test_long_list_can_be_opened_in_full(qapp, started, monkeypatch):  # noqa: F811
    ctl, _ = started("uninstall")
    monkeypatch.setattr(ctl._preview_loader, "load_for", lambda driver: None)
    page = to_summary(qapp, ctl)
    ctl._on_removal_preview(Preview(DRIVER_NOUVEAU, True,
                                    [Program(f"cuda-{i:02}", "<b>CUDA</b>") for i in range(30)]))
    assert "These 30 programs" in page.preview_card.label.text()
    assert page.preview_card.label.text().count("•") == pc.PREVIEW_SHORT
    assert page.preview_card.more_button.text() == "Show 22 more"
    page.preview_card.more_button.click()
    assert page.preview_card.label.text().count("•") == 30
    assert not page.preview_card.more_button.isVisibleTo(ctl.main)
