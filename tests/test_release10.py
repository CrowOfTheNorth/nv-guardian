# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Going back to another driver: Settings and Uninstall show the same preview,
run the same action and explain a failure in the same words."""

import json

import pytest
from test_controller import FORBIDDEN, visible_page_texts
from test_phase4 import PW, app_env, open_restore, settle, started  # noqa: F401 (fixtures)
from test_release9 import to_summary

from conftest import wait_until
from nvidia_guardian import uninstall as un
from nvidia_guardian.constants import NOTHING_CHANGED_TEXT
from nvidia_guardian.ui import preview_card as pc
from nvidia_guardian.uninstall import DRIVER_NOUVEAU, DRIVER_RPMFUSION, Preview, Program

LEFT = ["18 of the 18 packages of the signed driver were removed.",
        "Updates for the kernel and the driver are still on hold."]
CONFLICT = ("error: RPM Fusion's driver can't be installed next to: cuda-nvml-devel-13.0-1.x86_64. "
            "They contain the same files. Nothing was changed.")


@pytest.mark.parametrize("code, output, left, expected", [
    (1, ["error: enable RPM Fusion nonfree first: https://rpmfusion.org/Configuration"], [],
     un.NO_RPMFUSION_TEXT),
    (47, ["x"], [], un.CONFLICT_TEXT[DRIVER_RPMFUSION]),
    (48, ["x"], [], un.KEPT_TEXT),
    (40, ["x"], [], un.NO_SOURCES_TEXT),
    (42, ["x"], [], NOTHING_CHANGED_TEXT[42]),
    (45, ["x"], [], NOTHING_CHANGED_TEXT[45]),
    (1, ["x"], [], None), (44, ["x"], [], None)])
def test_failure_in_plain_words(code, output, left, expected):
    assert un.restore_failed_text(DRIVER_RPMFUSION, code, output, left) == expected


def test_conflict_names_what_is_in_the_way():
    text = un.restore_failed_text(DRIVER_RPMFUSION, 47, ["==> x", CONFLICT], [])
    assert "This is in the way: cuda-nvml-devel. If" in text
    other = "error: RPM Fusion's driver doesn't go together with: a b. Nothing was changed."
    assert "in the way: a, b. If" in un.restore_failed_text(DRIVER_RPMFUSION, 47, [other], [])
    assert "nouveau" in un.restore_failed_text(DRIVER_NOUVEAU, 47, [], [])


def test_stopped_part_way_says_how_it_is_and_what_to_do():
    text = un.restore_failed_text(DRIVER_RPMFUSION, 44, [], LEFT)
    assert all(f"• {line}" in text for line in LEFT)
    assert "don't restart" in text and "Try again" in text and "open Setup" in text
    assert "Nothing was changed" not in text


def fail_restore(d, code, lines):
    (d / "restore.out").write_text("".join(f"{line}\n" for line in lines))
    (d / "restore.exit").write_text(f"{code}\n")


CASES = [(47, [CONFLICT], []), (48, ["error: RPM Fusion's driver can't be built"], []),
         (44, ["error: x", *(f"@@LEFT {line}" for line in LEFT)], LEFT)]


@pytest.mark.parametrize("code, lines, left", CASES)
def test_settings_and_uninstall_say_the_same(qapp, started, code, lines, left):  # noqa: F811
    ctl, d = started("uninstall")
    fail_restore(d, code, lines)
    expected = un.restore_failed_text(DRIVER_RPMFUSION, code, lines, left)
    page = open_restore(qapp, ctl)
    page.restore_confirm.setChecked(True)
    for f in page.restore_fields:
        f.setText(PW)
    page.restore_button.click()
    settle(qapp, ctl)
    assert page.restore_status.text() == expected
    assert page.restore_output.isVisibleTo(ctl.main) and not page.reboot_button.isVisibleTo(ctl.main)
    assert page.restore_button.text() == "Try again"

    page = to_summary(qapp, ctl, DRIVER_RPMFUSION)
    assert wait_until(qapp, page.preview_card.ready)
    page.uninstall_button.click()
    assert wait_until(qapp, lambda: page.retry_button.isVisibleTo(ctl.main))
    assert page.run_status.text() == expected and page.output.isVisibleTo(ctl.main)
    shown = [t for t in visible_page_texts(ctl.main) if t != page.output.toPlainText()]
    assert [t for t in shown if any(f in t.lower() for f in FORBIDDEN)] == []


def test_settings_shows_the_preview_first(qapp, started, monkeypatch):  # noqa: F811
    ctl, _ = started("uninstall")
    asked = []
    monkeypatch.setattr(ctl._preview_loader, "load_for", asked.append)  # no answer yet
    ctl.open_settings()
    settle(qapp, ctl)
    page = ctl.settings_page
    page.restore_open_button.click()
    page.restore_confirm.setChecked(True)
    assert asked == [DRIVER_RPMFUSION] and not page.restore_button.isEnabled()
    assert page.restore_preview.label.text() == pc.PREVIEW_CHECKING
    ctl._on_removal_preview(Preview(DRIVER_RPMFUSION, True, [], [Program("gpu-monitor")]))
    assert page.restore_button.isEnabled()
    text = page.restore_preview.label.text()
    assert "gpu-monitor" in text and text.endswith("choose Cancel.")
    # Opened again: asked again.
    page.restore_cancel.click()
    page.restore_open_button.click()
    assert len(asked) == 2 and not page.restore_preview.ready()
    ctl._preview_timed_out()
    assert page.restore_preview.label.text() == pc.PREVIEW_FAILED


def test_both_pages_get_their_answer(qapp, started, monkeypatch):  # noqa: F811
    ctl, _ = started("uninstall")
    monkeypatch.setattr(ctl._preview_loader, "load_for", lambda driver: None)
    ctl.open_settings()
    settle(qapp, ctl)
    ctl.settings_page.restore_open_button.click()
    page = to_summary(qapp, ctl, DRIVER_NOUVEAU)
    ctl._on_removal_preview(Preview(DRIVER_RPMFUSION, True))
    assert ctl.settings_page.restore_preview.ready() and not page.preview_card.ready()
    ctl._on_removal_preview(Preview(DRIVER_NOUVEAU, True))
    assert page.preview_card.ready() and not ctl._preview_timer.isActive()


def test_steps_are_shown_while_it_runs(qapp, started):  # noqa: F811
    from nvidia_guardian.backend import parse_progress

    ctl, _ = started("uninstall")
    step = parse_progress("@@PROGRESS 2 5 Building the driver for this computer")
    skipped = parse_progress("@@PROGRESS-SKIP 4 5 Switching to RPM Fusion's driver")
    for show, label in ((ctl.settings_page.restore_progress, ctl.settings_page.restore_status),
                        (ctl.uninstall_page.on_progress, ctl.uninstall_page.run_status)):
        show(step)
        show(skipped)
        assert label.text().endswith("\nBuilding the driver for this computer…")


def test_fixture_previews_match_the_backend():
    from conftest import FIXTURES

    d = json.loads((FIXTURES / "uninstall" / "restore-preview-rpmfusion.json").read_text())
    assert d["removed"] == [] and d["may_be_removed"]  # one transaction: nothing is certain
