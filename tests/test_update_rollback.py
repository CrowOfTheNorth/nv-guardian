# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Updating without a safety copy, too little disk space, and what the app says
after an update was cut off."""

import json

import pytest

from conftest import wait_until
from nv_guardian.backend import HELPER_ACTIONS
from nv_guardian.constants import (
    EXIT_NO_COPY,
    EXIT_NO_SPACE,
    NO_COPY_ANYWAY,
    NO_COPY_NOT_NOW,
    NO_COPY_QUESTION,
    NOTHING_CHANGED_TEXT,
    update_failed_text,
)
from nv_guardian.models import StatusInfo
from nv_guardian.settings import load_settings
from nv_guardian.snapshot import NOT_RECOVERED, RECOVERED, TRAY_WARNING, UNFINISHED, recovery_text
from nv_guardian.ui.update_page import END_REBOOT, END_WAITING
from test_controller import FORBIDDEN, app_env, run_update  # noqa: F401  (app_env is a fixture)

AT = "2026-12-07T03:21:14+01:00"


def set_status(d, **keys):
    data = json.loads((d / "status.json").read_text())
    data.update(keys)
    (d / "status.json").write_text(json.dumps(data))


def no_copy(qapp, app_env):
    ctl, _, _, page, messages, d = app_env("update-available")
    ctl.open_update_window()
    (d / "update-without-copy.out").write_text((d / "update.out").read_text() + "went without\n")
    (d / "update-without-copy.exit").write_text("20\n")
    (d / "update.out").write_text("@@PROGRESS 2 11 Downloading the new driver\n")
    (d / "update.exit").write_text(f"{EXIT_NO_COPY}\n")
    run_update(qapp, ctl)
    return ctl, page, d


def runs(d):
    return json.loads((d / ".fake-runs.json").read_text()) if (d / ".fake-runs.json").exists() else {}


def test_no_copy_asks_and_not_now_is_the_default(qapp, app_env):  # noqa: F811
    ctl, page, d = no_copy(qapp, app_env)
    assert page.end_state == END_WAITING and page.result_label.text() == NO_COPY_QUESTION
    assert not page.not_now_button.isHidden() and not page.anyway_button.isHidden()
    assert page.not_now_button.text() == NO_COPY_NOT_NOW and page.anyway_button.text() == NO_COPY_ANYWAY
    assert page.not_now_button.isDefault()
    assert not page.anyway_button.isDefault() and not page.anyway_button.autoDefault()
    assert page.update_button.isHidden() and not page.update_button.isDefault()
    page.not_now_button.click()
    assert page.anyway_button.isHidden() and page.not_now_button.isHidden()
    assert page.result_label.text() == NOTHING_CHANGED_TEXT[EXIT_NO_COPY]
    assert not ctl.busy() and "update-without-copy" not in runs(d)


def test_no_copy_goes_on_only_after_the_second_button(qapp, app_env, caplog):  # noqa: F811
    ctl, page, d = no_copy(qapp, app_env)
    with caplog.at_level("WARNING"):
        page.anyway_button.click()
    assert "without a way back" in caplog.text
    assert ctl.busy() and wait_until(qapp, lambda: not ctl.busy())
    assert page.end_state == END_REBOOT and runs(d)["update-without-copy"] == 1
    assert page.anyway_button.isHidden() and "went without" in ctl.diagnostics_text()
    # An ordinary update never becomes one without a copy by itself.
    (d / "update.out").write_text("ordinary run\n")
    run_update(qapp, ctl)
    assert runs(d)["update-without-copy"] == 1 and "went without" not in ctl.diagnostics_text()


def test_helper_knows_the_action():
    from pathlib import Path

    helper = (Path(__file__).resolve().parent.parent / "helper" / "nv-guardian-helper").read_text()
    assert "update-without-copy" in HELPER_ACTIONS
    assert '"update-without-copy": ("update", "--yes", "--progress", "--without-copy")' in helper
    assert '"update": ("update", "--yes", "--progress"),' in helper


def test_no_space_says_where(qapp, app_env):  # noqa: F811
    ctl, _, _, page, _, d = app_env("update-available")
    ctl.open_update_window()
    line = "The startup partition (/boot): 120 MB free, about 270 MB needed"
    (d / "update.out").write_text(f"@@PROGRESS 2 11 Downloading the new driver\n@@LEFT {line}\n")
    (d / "update.exit").write_text(f"{EXIT_NO_SPACE}\n")
    run_update(qapp, ctl)
    text = page.result_label.text()
    assert f"• {line}" in text and "nothing was changed" in text
    assert not page.details_visible() and page.update_button.text() == "Try again"
    assert update_failed_text(EXIT_NO_SPACE, []) == NOTHING_CHANGED_TEXT[EXIT_NO_SPACE]


def test_recovery_worked(qapp, app_env, tmp_path):  # noqa: F811
    ctl, tray, _, _, messages, d = app_env("up-to-date")
    home = ctl.home
    assert home.recovery_card.isHidden()
    set_status(d, recovery={"result": "restored", "at": AT, "left": []})
    ctl.refresh()
    assert wait_until(qapp, lambda: not home.recovery_card.isHidden())
    assert home.recovery_label.text() == RECOVERED and tray.state.kind != TRAY_WARNING
    assert not home.recovery_button.isHidden() and home.repair_button.isHidden()
    assert messages.count(RECOVERED) == 1
    home.recovery_button.click()
    assert home.recovery_card.isHidden()
    assert load_settings(tmp_path / "settings.json").recovery_seen == AT
    ctl._show_recovery()
    assert home.recovery_card.isHidden() and messages.count(RECOVERED) == 1
    # Another one later is a new message.
    set_status(d, recovery={"result": "restored", "at": "2027-01-02T10:00:00+01:00", "left": []})
    ctl.refresh()
    assert wait_until(qapp, lambda: not home.recovery_card.isHidden())


@pytest.mark.parametrize("result", ["incomplete", "unfinished"])
def test_recovery_did_not_work(qapp, app_env, result):  # noqa: F811
    ctl, tray, notes, page, messages, d = app_env("up-to-date")
    set_status(d, recovery={"result": result, "at": AT, "left": ["The package x is still installed."]})
    ctl.refresh()
    assert wait_until(qapp, lambda: not ctl.home.recovery_card.isHidden())
    text = UNFINISHED if result == "unfinished" else NOT_RECOVERED
    assert ctl.home.recovery_label.text() == text and messages == []
    assert [(a[1], a[2], a[4]) for a in notes.actions] == [(text, "Repair now", True)]
    assert ("interrupted" in notes.actions[0][0]) == (result == "unfinished")
    assert tray.state.kind == TRAY_WARNING and tray.state.title == "The last driver update needs a repair."
    assert ctl.home.summary_text() == "✘ Not ready for anti-cheat games · The last driver update needs a repair"
    assert ctl.home.state_label.isHidden()  # said once, in the card
    assert ctl.home.recovery_button.isHidden() and not ctl.home.repair_button.isHidden()
    (d / "update.out").write_text("@@PROGRESS 1 11 Undoing an earlier update that was cut off\n")
    (d / "update.exit").write_text("20\n")
    ctl.home.repair_button.click()
    assert ctl.busy() and wait_until(qapp, lambda: not ctl.busy())
    assert runs(d) == {"update": 1} and page.end_state == END_REBOOT


def test_repair_comes_before_restart():
    from nv_guardian.snapshot import Snapshot, derive_tray_state

    st = StatusInfo.from_dict({"reboot_required": True, "recovery": {"result": "incomplete", "at": AT}})
    assert derive_tray_state(Snapshot(status=st, check=None, available=None)).kind == TRAY_WARNING


def test_recovery_in_an_old_or_odd_status():
    assert recovery_text(None) == "" and recovery_text(StatusInfo.from_dict({})) == ""
    for odd in (None, "x", [], {"result": 3, "left": "x"}):
        assert recovery_text(StatusInfo.from_dict({"recovery": odd})) == ""


@pytest.mark.parametrize("text", [NO_COPY_QUESTION, NO_COPY_ANYWAY, RECOVERED, NOT_RECOVERED, UNFINISHED,
                                  NOTHING_CHANGED_TEXT[EXIT_NO_COPY], NOTHING_CHANGED_TEXT[EXIT_NO_SPACE]])
def test_plain_words(text):
    assert not [w for w in FORBIDDEN if w in text.lower()]
