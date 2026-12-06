# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tray state derivation and popup text, from the fixture scenarios."""

import json

import pytest

from conftest import FIXTURES
from nvidia_guardian.models import AvailableInfo, CheckResult, StatusInfo, read_available
from nvidia_guardian.snapshot import (
    HELD_SECURITY_TEXT,
    TRAY_BUSY,
    TRAY_OK,
    TRAY_REBOOT,
    TRAY_UPDATE,
    TRAY_WARNING,
    Snapshot,
    derive_tray_state,
    friendly_time,
    popup_text,
)


def load(name):
    d = FIXTURES / name
    return Snapshot(
        status=StatusInfo.from_dict(json.loads((d / "status.json").read_text())),
        check=CheckResult.from_dict(json.loads((d / "check.json").read_text())),
        available=read_available(d / "available.json"),
    )


@pytest.mark.parametrize("name, kind", [
    ("up-to-date", TRAY_OK),
    ("update-available", TRAY_UPDATE),
    ("held-20-days", TRAY_UPDATE),
    ("reboot-pending", TRAY_REBOOT),
    ("offline", TRAY_WARNING),
    ("cant-verify", TRAY_WARNING),
    ("update-fails", TRAY_UPDATE),
    ("setup-incomplete", TRAY_WARNING),
])
def test_scenarios(name, kind):
    assert derive_tray_state(load(name)).kind == kind


def test_busy_wins():
    assert derive_tray_state(load("reboot-pending"), busy=True).kind == TRAY_BUSY


def test_skipped_update_shows_ok_with_note():
    state = derive_tray_state(load("update-available"), skipped=True)
    assert state.kind == TRAY_OK and any("Skipped" in d for d in state.details)


def test_setup_problems_listed():
    state = derive_tray_state(load("setup-incomplete"))
    assert state.details == [
        "An old security key that anti-cheat games reject is still installed.",
        "Startup settings needed by anti-cheat games are missing.",
        "The Universal Blue security key isn't installed yet.",
    ]


def test_unreadable_backend_is_a_warning():
    snap = load("up-to-date")
    snap.status = None
    assert derive_tray_state(snap).kind == TRAY_WARNING
    assert derive_tray_state(Snapshot()).kind == TRAY_WARNING


def test_no_check_yet():
    snap = load("up-to-date")
    snap.available = None
    state = derive_tray_state(snap)
    assert state.kind == TRAY_WARNING and "hasn't checked" in state.title


def test_popup_text_and_held_sentence():
    av = AvailableInfo(update_available=True, available_driver="625.12.04",
                       available_kernel="7.4.2", held_days=13)
    assert popup_text(av) == "NVIDIA 625.12.04 is available. Includes a Linux system update."
    av.held_days = 14
    assert popup_text(av).endswith(HELD_SECURITY_TEXT)
    assert HELD_SECURITY_TEXT in popup_text(load("held-20-days").available)


def test_friendly_time():
    assert friendly_time(None) == "never"
    assert friendly_time("garbage") == "garbage"
    assert friendly_time("2026-12-06T08:00:00") == "Dec 6, 2026, 08:00"


def test_headline_variants():
    from nvidia_guardian.snapshot import update_headline, update_summary

    base = dict(update_available=True, current_driver="620.85.02", current_kernel="7.3.6-300.fc45.x86_64")
    both = AvailableInfo(**base, available_driver="625.12.04", available_kernel="7.4.2-200.fc45.x86_64")
    assert update_summary(both) == "NVIDIA 625.12.04 is available. Includes a Linux system update."
    driver_only = AvailableInfo(**base, available_driver="625.12.04", available_kernel="7.3.6-300.fc45.x86_64")
    assert update_summary(driver_only) == "NVIDIA 625.12.04 is available."
    kernel_only = AvailableInfo(**base, available_driver="620.85.02", available_kernel="7.4.2-200.fc45.x86_64")
    assert update_headline(kernel_only) == "A Linux system update for your NVIDIA 620.85.02 driver is available."
    for av in (both, driver_only, kernel_only):
        assert "fc45" not in update_summary(av) and "7.4.2" not in update_summary(av)
