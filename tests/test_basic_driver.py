# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""The NVIDIA driver couldn't be put back, and Fedora's basic one starts until the next update."""

import json

from conftest import wait_until
from nv_guardian.constants import BASIC_DRIVER_MARK, BASIC_DRIVER_TEXT, EXIT_LEFTOVERS, update_failed_text
from nv_guardian.snapshot import BASIC_DRIVER, BASIC_DRIVER_NOTE, TRAY_WARNING
from nv_guardian.ui.update_page import BASIC_NOTE, BASIC_RUNNING_TITLE, END_FAILED, END_REBOOT, REPAIR_TITLE
from test_controller import FORBIDDEN, app_env, run_update  # noqa: F401  (app_env is a fixture)

AT = "2026-12-06T09:00:00-05:00"
LEFT = "Kernel 7.3.6-300.fc45.x86_64 has no signed NVIDIA driver."


def fail_update(d, mark=True):
    (d / "update.out").write_text("@@PROGRESS 7 11 Replacing the old driver\n"
                                  f"@@LEFT {LEFT}\n" + (f"{BASIC_DRIVER_MARK}\n" if mark else ""))
    (d / "update.exit").write_text(f"{EXIT_LEFTOVERS}\n")


def set_recovery(d):
    st = json.loads((d / "status.json").read_text())
    st["recovery"] = {"result": "nouveau", "at": AT, "left": [LEFT]}
    (d / "status.json").write_text(json.dumps(st))


def test_failed_update_says_what_happens_next(qapp, app_env):  # noqa: F811
    ctl, _, notes, page, _, d = app_env("update-available")
    ctl.open_update_window()
    fail_update(d)
    set_recovery(d)
    run_update(qapp, ctl)
    assert page.end_state == END_FAILED and page.result_label.text() == BASIC_DRIVER_TEXT
    assert not page.update_button.isHidden() and page.update_button.text() == "Try again"
    assert not page.reboot_button.isHidden() and page.skip_button.isHidden()
    assert not page.details_visible() and BASIC_DRIVER_MARK not in page.output_view.toPlainText()
    # Home says it too, but there's no second notification for it.
    assert wait_until(qapp, lambda: ctl.home.recovery_label.text() == BASIC_DRIVER)
    assert notes.actions == []


def test_other_leftovers_are_as_before(qapp, app_env):  # noqa: F811
    ctl, _, _, page, _, d = app_env("update-available")
    ctl.open_update_window()
    fail_update(d, mark=False)
    run_update(qapp, ctl)
    assert f"• {LEFT}" in page.result_label.text() and page.reboot_button.isHidden()


def test_after_the_restart(qapp, app_env):  # noqa: F811
    ctl, tray, notes, page, _, _ = app_env("update-basic-driver")
    assert ctl.home.recovery_label.text() == BASIC_DRIVER and not ctl.home.repair_button.isHidden()
    assert tray.state.kind == TRAY_WARNING and tray.state.details == [BASIC_DRIVER]
    assert [(a[0], a[1], a[2]) for a in notes.actions] == [
        ("NVIDIA driver needs repair", BASIC_DRIVER_NOTE, "Repair now")]
    assert ctl.open_update_window()
    assert page.header_label.text() == REPAIR_TITLE and page.subtitle_label.text() == BASIC_NOTE
    ctl.home.repair_button.click()
    assert page.header_label.text() == BASIC_RUNNING_TITLE
    assert wait_until(qapp, lambda: not ctl.busy())
    assert page.end_state == END_REBOOT
    assert wait_until(qapp, lambda: ctl.home.recovery_card.isHidden())


def test_repair_while_still_offline(qapp, app_env):  # noqa: F811
    ctl, _, notes, page, _, d = app_env("update-basic-driver")
    ctl.open_update_window()
    (d / "update.out").write_text("@@PROGRESS 1 11 Checking the Universal Blue security key\n")
    (d / "update.exit").write_text("42\n")
    set_recovery(d)  # the backend tried again, so there's a new time
    run_update(qapp, ctl)
    assert "internet connection" in page.result_label.text()
    assert wait_until(qapp, lambda: ctl.snapshot.status.recovery_at == AT)
    assert len(notes.actions) == 1  # only the one from the start


def test_plain_words():
    for text in (BASIC_DRIVER, BASIC_DRIVER_NOTE, BASIC_DRIVER_TEXT, update_failed_text(EXIT_LEFTOVERS, [LEFT, BASIC_DRIVER_MARK])):
        assert not [w for w in (*FORBIDDEN, "nouveau", "@@") if w in text.lower()]
        assert "basic graphics driver" in text and "next driver update" not in text
