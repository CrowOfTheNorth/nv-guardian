# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""What CrowOfTheNorth's VM test of release 12 found in the app."""

import json

import pytest

from conftest import wait_until
from nv_guardian.constants import EXIT_LEFTOVERS
from nv_guardian.snapshot import UNFINISHED_NOTE
from nv_guardian.ui.main_window import PAGE_HOME, PAGE_SETTINGS
from nv_guardian.ui.update_page import REPAIR_RUNNING_TITLE, REPAIR_TITLE
from test_controller import app_env, run_update  # noqa: F401  (app_env is a fixture)


def set_status(d, **values):
    st = json.loads((d / "status.json").read_text())
    st.update(values)
    (d / "status.json").write_text(json.dumps(st))


def test_interrupted_and_never_recovered(qapp, app_env):  # noqa: F811
    """9d: the service failed. An update is available too, but the repair comes first."""
    ctl, _, notes, page, _, d = app_env("update-available")
    before = len(notes.shown)
    set_status(d, recovery={"result": "unfinished", "at": "2026-12-07T09:00:00-05:00", "left": []})
    ctl.refresh()
    assert wait_until(qapp, lambda: notes.actions)
    assert [(a[0], a[1], a[2]) for a in notes.actions] == [
        ("Driver update interrupted", UNFINISHED_NOTE, "Repair now")]
    assert ctl.home.update_card.isHidden() and len(notes.shown) == before
    assert ctl.home.repair_button.text() == "Repair and update to 625.12.04"
    notes.on_click()  # the notification itself, not its button
    assert page.header_label.text() == REPAIR_TITLE and not ctl.busy()
    notes.actions[0][3]()
    assert ctl.busy()
    assert page.header_label.text() == REPAIR_RUNNING_TITLE
    assert wait_until(qapp, lambda: not ctl.busy())


def test_failed_undo_isnt_told_twice(qapp, app_env):  # noqa: F811
    ctl, _, notes, _, _, d = app_env("update-available")
    ctl.open_update_window()
    (d / "update.out").write_text("@@PROGRESS 7 11 Replacing the old driver\n@@LEFT The package x is missing.\n")
    (d / "update.exit").write_text(f"{EXIT_LEFTOVERS}\n")
    set_status(d, recovery={"result": "incomplete", "at": "2026-12-07T09:00:00-05:00", "left": ["x"]})
    run_update(qapp, ctl)
    assert wait_until(qapp, lambda: not ctl.home.recovery_card.isHidden())
    assert notes.actions == []


@pytest.mark.parametrize("page, popup", [(PAGE_HOME, False), (PAGE_SETTINGS, True), ("minimized", True), (None, True)])
def test_no_popup_for_what_the_window_shows(qapp, app_env, page, popup):  # noqa: F811
    ctl, _, notes, *_ = app_env("update-available")
    notes.shown.clear()
    ctl._prompted.clear()
    if page == "minimized":
        ctl.open_home()
        ctl.main.showMinimized()
    elif page:
        ctl.navigate(page)
    ctl.maybe_prompt()  # opening a page may have looked already
    assert len(notes.shown) == popup
    ctl.main.hide()
    assert ctl.maybe_prompt() is False  # seen once is enough


def test_opening_home_closes_the_popup(app_env):  # noqa: F811
    ctl, _, notes, *_ = app_env("update-available")
    closed = notes.closed
    ctl.open_home()
    assert notes.closed == closed + 1
