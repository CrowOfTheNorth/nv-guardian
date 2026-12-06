# SPDX-FileCopyrightText: 2026 NV Guardian contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Parsing signed-nvidia JSON, including broken and offline cases."""

import json

from conftest import FIXTURES
from nvidia_guardian.models import (
    AvailableInfo,
    CheckResult,
    StatusInfo,
    load_json_object,
    read_available,
)


def test_available_update(tmp_path):
    av = read_available(FIXTURES / "update-available" / "available.json")
    assert av.has_update and av.update_key == ("625.12.04", "7.4.2-200.fc45.x86_64")
    assert av.held_days == 2 and av.error is None


def test_available_up_to_date():
    av = read_available(FIXTURES / "up-to-date" / "available.json")
    assert av.update_available is False and not av.has_update and av.update_key is None


def test_available_offline_keeps_error_and_last_values():
    av = read_available(FIXTURES / "offline" / "available.json")
    assert av.error.startswith("could not reach ghcr.io")
    assert not av.has_update
    assert av.current_driver == "620.85.02"


def test_available_missing_or_corrupt(tmp_path):
    assert read_available(tmp_path / "nope.json") is None
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    assert read_available(bad) is None
    bad.write_text("[1, 2]")
    assert read_available(bad) is None


def test_available_never_guesses_a_version():
    # update_available true but no version: not an update.
    assert not AvailableInfo.from_dict({"update_available": True}).has_update
    assert not AvailableInfo.from_dict(
        {"update_available": True, "available_driver": "625.12.04"}).has_update


def test_available_wrong_types_become_none():
    av = AvailableInfo.from_dict({"update_available": "yes", "held_days": True,
                                  "available_driver": 5, "error": ""})
    assert av.update_available is None and av.held_days is None
    assert av.available_driver is None and av.error is None


def test_status_parsing():
    st = StatusInfo.from_dict(json.loads((FIXTURES / "reboot-pending" / "status.json").read_text()))
    assert st.reboot_required is True
    assert st.installed_driver == "625.12.04" and st.installed_signer == "ublue kernel"
    assert StatusInfo.from_dict({"installed_kmod": "junk"}).installed_driver is None


def test_check_parsing_and_failures():
    ck = CheckResult.from_dict(json.loads((FIXTURES / "setup-incomplete" / "check.json").read_text()))
    assert ck.overall == "fail"
    assert [i.id for i in ck.failures] == ["foreign_mok", "kargs"]
    assert ck.failures[1].fix_hint == "sudo signed-nvidia kargs --apply"


def test_check_ignores_malformed_items():
    ck = CheckResult.from_dict({"overall": "maybe", "checks": [
        {"id": "a", "status": "pass", "message": "ok"}, {"id": "b", "status": "weird"}, "x"]})
    assert ck.overall is None and [i.id for i in ck.items] == ["a"]


def test_load_json_object():
    assert load_json_object(None) is None
    assert load_json_object("") is None
    assert load_json_object('{"a": 1}') == {"a": 1}
