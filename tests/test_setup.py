# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Phase 3: GPU probe, setup stage derivation, the fake helper's effects, and
the setup assistant end to end with --fake-backend fixtures."""

import json
import re
import subprocess
import sys

import pytest

from conftest import FIXTURES, wait_until
from nv_guardian.backend import REPO_ROOT, FakeBackend
from nv_guardian.fake_helper import apply_effects
from nv_guardian.models import CheckResult, KargsInfo, StatusInfo
from nv_guardian.probe import Gpu, SystemFacts, parse_lspci
from nv_guardian.settings import autostart_enabled, load_settings
from nv_guardian.setup_stage import (
    STAGE_DONE,
    STAGE_ENROLL,
    STAGE_ENROLL_REBOOT,
    STAGE_ERROR,
    STAGE_FINISH,
    STAGE_FIRMWARE,
    STAGE_INSTALL,
    STAGE_INSTALL_REBOOT,
    STAGE_KARGS,
    STAGE_KARGS_REBOOT,
    STAGE_OTHER,
    STAGE_REMOVE_KEY,
    STAGE_REMOVE_REBOOT,
    STAGE_UNSUPPORTED,
    SetupFacts,
    derive_stage,
)
from nv_guardian.ui.setup_assistant import CHECKED_IOMMU_LATER, PAGE_CHECKED, PAGE_OLD_TOOL

RTX_5080 = ("01:00.0 VGA compatible controller [0300]: NVIDIA Corporation GB203 "
            "[GeForce RTX 5080] [10de:2c02] (rev a1)")
GTX_1080 = ("01:00.0 VGA compatible controller [0300]: NVIDIA Corporation GP104 "
            "[GeForce GTX 1080] [10de:1b80] (rev a1)")
AMD_IGPU = ("0e:00.0 VGA compatible controller [0300]: Advanced Micro Devices, Inc. [AMD/ATI] "
            "Raphael [1002:164e] (rev c1)")
AUDIO = "01:00.1 Audio device [0403]: NVIDIA Corporation Device [10de:22e9] (rev a1)"


# ---- probe ---------------------------------------------------------------------

def test_parse_lspci_finds_display_controllers_only():
    gpus = parse_lspci("\n".join([RTX_5080, AUDIO, AMD_IGPU]))
    assert [(g.vendor, g.chip, g.name) for g in gpus] == [
        ("nvidia", "GB203", "GeForce RTX 5080"), ("other", None, gpus[1].name)]
    assert gpus[0].supported is True and gpus[1].supported is None


@pytest.mark.parametrize("chip,supported", [
    ("TU116", True), ("GA102", True), ("AD104", True), ("GB203", True), ("GH100", True),
    ("GP104", False), ("GM204", False), ("GK110", False), ("GV100", False), ("XY999", None)])
def test_gpu_generation(chip, supported):
    assert Gpu("nvidia", chip, "x").supported is supported


def test_parse_lspci_handles_nothing():
    assert parse_lspci(None) == [] and parse_lspci("") == []


# ---- derive_stage ----------------------------------------------------------------

def facts_from(name, *, lspci=None):
    d = FIXTURES / name
    b = FakeBackend(d)

    def obj(n, cls):
        text = b.read_fixture(n)
        return cls.from_dict(json.loads(text)) if text else None

    text = lspci if lspci is not None else b.lspci_fixture()
    return SetupFacts(obj("status", StatusInfo), obj("check", CheckResult), obj("kargs", KargsInfo),
                      SystemFacts(parse_lspci(text), b.is_atomic(), True))


def fresh_state(after):
    """setup-fresh's state once the folder ``after`` (e.g. 'after-reboot-2') is applied."""
    return facts_from(f"setup-fresh/{after}") if after else facts_from("setup-fresh")


@pytest.mark.parametrize("after,stage", [
    ("", STAGE_KARGS),
    ("after-kargs", STAGE_KARGS_REBOOT),
    ("after-reboot-1", STAGE_ENROLL),
    ("after-setup", STAGE_ENROLL_REBOOT),
    ("after-reboot-2", STAGE_INSTALL),
    ("after-update", STAGE_INSTALL_REBOOT),
    ("after-reboot-3", STAGE_REMOVE_KEY),
    ("after-mok-cleanup", STAGE_REMOVE_REBOOT),
    ("after-reboot-4", STAGE_FINISH),
])
def test_fresh_install_chain(after, stage):
    r = derive_stage(fresh_state(after), switched_here=True)
    assert r.stage == stage and not r.missed


@pytest.mark.parametrize("name,stage,missed", [
    ("setup-key-missed", STAGE_ENROLL, True),
    ("setup-remove-key", STAGE_REMOVE_KEY, False),
    ("setup-already-fortnite", STAGE_FINISH, False),
    ("setup-already-nv-guardian", STAGE_FINISH, False),
    ("setup-unsupported-gpu", STAGE_UNSUPPORTED, False),
    ("setup-test-no-gpu", STAGE_KARGS, False),
    ("setup-firmware", STAGE_FIRMWARE, False),
    ("setup-atomic", STAGE_UNSUPPORTED, False),
    ("setup-incomplete", STAGE_KARGS, False),
    ("up-to-date", STAGE_FINISH, False),
])
def test_scenarios(name, stage, missed):
    r = derive_stage(facts_from(name))
    assert (r.stage, r.missed) == (stage, missed)


def test_already_set_up_wording_flags():
    r = derive_stage(facts_from("setup-already-fortnite"))
    assert r.already_set_up and r.via_fortnite and not r.needs_intro
    r = derive_stage(facts_from("setup-already-nv-guardian"))
    assert r.already_set_up and not r.via_fortnite
    r = derive_stage(fresh_state("after-reboot-4"), switched_here=True)
    assert not r.already_set_up


def test_setup_complete_means_done():
    assert derive_stage(facts_from("up-to-date"), setup_complete=True).stage == STAGE_DONE


def test_intro_only_when_switching_the_driver():
    assert derive_stage(facts_from("setup-fresh")).needs_intro
    assert not derive_stage(facts_from("setup-fresh"), switched_here=True).needs_intro
    # The Universal Blue driver is already there: nothing gets replaced.
    assert not derive_stage(facts_from("setup-remove-key")).needs_intro


def test_missed_steps_after_reboot():
    f = fresh_state("after-kargs")
    f.status.boot_id = "boot-9"          # rebooted, but the settings still aren't active
    r = derive_stage(f, switched_here=True)
    assert (r.stage, r.missed) == (STAGE_KARGS, True)
    f = fresh_state("after-mok-cleanup")
    f.status.boot_id = "boot-9"
    f.status.mok_delete_pending = False
    r = derive_stage(f, switched_here=True)
    assert (r.stage, r.missed) == (STAGE_REMOVE_KEY, True)


def test_unsupported_and_error_cases():
    assert derive_stage(facts_from("up-to-date", lspci=GTX_1080)).stage == STAGE_UNSUPPORTED
    r = derive_stage(facts_from("up-to-date", lspci=AMD_IGPU))
    assert r.stage == STAGE_UNSUPPORTED and "No NVIDIA" in r.problems[0]
    f = facts_from("up-to-date")
    f.status = None
    assert derive_stage(f).stage == STAGE_ERROR


def test_firmware_problems_come_with_fixes():
    r = derive_stage(facts_from("setup-firmware"))
    assert len(r.problems) == len(r.fixes) == 2
    assert "Secure Boot" in r.fixes[0] and "IOMMU" in r.fixes[1]


def iommu_is(checks: list, status: str):
    for c in checks:
        if c["id"] == "iommu":
            c["status"] = status


def test_an_intel_iommu_that_is_still_off_goes_on_to_the_startup_settings():
    """Fedora leaves it off until Setup adds intel_iommu=on, so the firmware isn't the problem."""
    f = facts_from("setup-fresh")
    d = json.loads((FIXTURES / "setup-fresh" / "check.json").read_text())
    iommu_is(d["checks"], "warn")
    f.check = CheckResult.from_dict(d)
    assert derive_stage(f).stage == STAGE_KARGS
    # The restart didn't turn it on either: now it is the firmware.
    f = fresh_state("after-reboot-1")
    next(i for i in f.check.items if i.id == "iommu").status = "fail"
    r = derive_stage(f)
    assert r.stage == STAGE_FIRMWARE and "VT-d" in r.fixes[0]


def test_other_failures():
    f = facts_from("up-to-date")
    f.check = CheckResult.from_dict({"overall": "fail", "checks": [
        {"id": "bpf_lsm", "status": "fail", "message": "BPF LSM not active"}]})
    r = derive_stage(f)
    assert r.stage == STAGE_OTHER and r.problems


# ---- fake helper -------------------------------------------------------------------

def run_fake(d, action, stdin=""):
    return subprocess.run([sys.executable, "-m", "nv_guardian.fake_helper", str(d), action],
                          input=stdin, capture_output=True, text=True, cwd=REPO_ROOT,
                          env={"NG_FAKE_DELAY": "0", "PYTHONPATH": str(REPO_ROOT)}, check=False)


def test_fake_helper_password_on_stdin(scenario):
    d = scenario("setup-fresh")
    bad = run_fake(d, "setup", "short\n")
    assert bad.returncode == 1 and "short" not in bad.stdout
    ok = run_fake(d, "setup", "12345678\n")
    assert ok.returncode == 20
    assert "one-time password received (8 characters)" in ok.stdout
    assert "12345678" not in ok.stdout + ok.stderr


def test_fake_helper_applies_numbered_effects(scenario):
    d = scenario("setup-fresh")
    assert apply_effects(str(d), "reboot") == "after-reboot-1"
    assert json.loads((d / "status.json").read_text())["boot_id"] == "boot-2"
    assert apply_effects(str(d), "reboot") == "after-reboot-2"
    assert apply_effects(str(d), "check-update") is None


def test_fake_backend_lspci_and_atomic(scenario):
    normal = FakeBackend(scenario("up-to-date"))
    assert "GB203" in normal.lspci_fixture() and not normal.is_atomic()
    assert "GP104" in FakeBackend(scenario("setup-unsupported-gpu")).lspci_fixture()
    assert FakeBackend(scenario("setup-atomic")).is_atomic()


# ---- password rules --------------------------------------------------------------------

def test_password_rules():
    from nv_guardian.ui.setup_assistant import password_problem

    assert password_problem("12345678", "12345678") is None
    assert "at least 8" in password_problem("1234567", "1234567")
    assert "match" in password_problem("12345678", "12345679")
    assert "US keyboard" in password_problem("pässwort1", "pässwort1")
    assert "at most" in password_problem("x" * 257, "x" * 257)


def test_phone_text_lists_every_step():
    from nv_guardian.ui.setup_assistant import GUIDE_STEPS, phone_text

    text = phone_text("delete")
    assert "Delete MOK" in text and len(text.splitlines()) == len(GUIDE_STEPS["delete"]) + 2


# ---- assistant end to end ------------------------------------------------------------------

@pytest.fixture
def setup_env(qapp, scenario, tmp_path):
    from test_controller import FakeFetcher, FakeNotifications

    from nv_guardian.controller import AppController
    from nv_guardian.events import LocalEventBus
    from nv_guardian.models import DriverVersionInfo
    from nv_guardian.ui.main_window import MainWindow
    from nv_guardian.ui.tray import TrayIcon

    made = []

    def make(name):
        d = scenario(name)
        main = MainWindow(label="FAKE BACKEND", fetcher=FakeFetcher(),
                          detect_fn=lambda: DriverVersionInfo("x", "y"))
        ctl = AppController(FakeBackend(d), TrayIcon(label="FAKE BACKEND"), FakeNotifications(),
                            main, bus=LocalEventBus(),
                            settings_file=tmp_path / "settings.json",
                            autostart_file=tmp_path / "autostart" / "nv-guardian.desktop")
        messages = []
        ctl.message.connect(lambda t, b: messages.append(b))
        ctl.start()
        assert wait_until(qapp, lambda: ctl.snapshot is not None)
        made.append(ctl)
        return ctl, messages, d

    yield make
    for ctl in made:
        ctl.stop()
        ctl.main.close()


def open_at(qapp, ctl, page=None):
    a = ctl.setup_assistant()
    a.open()
    assert wait_until(qapp, lambda: a.page_name not in (None, "loading"))
    if page is not None:
        assert a.page_name == page
    return a


def click(qapp, a, key, then=None):
    a.page.buttons[key].click()
    if then is not None:
        assert wait_until(qapp, lambda: a.page_name == then), a.page_name


def enter_password(a, first, second=None):
    f1, f2 = a.password_fields
    f1.setText(first)
    f2.setText(first if second is None else second)


def test_full_walkthrough_from_rpmfusion(qapp, setup_env, tmp_path):
    ctl, messages, d = setup_env("setup-fresh")
    a = open_at(qapp, ctl, "checked")
    click(qapp, a, "continue", "intro")
    click(qapp, a, "continue", STAGE_KARGS)
    assert load_settings(tmp_path / "settings.json").switched_here
    click(qapp, a, "apply", STAGE_KARGS_REBOOT)
    click(qapp, a, "reboot")
    assert autostart_enabled(tmp_path / "autostart" / "nv-guardian.desktop")
    assert wait_until(qapp, lambda: not ctl.busy())
    a.recheck()                                    # "after the restart"
    assert wait_until(qapp, lambda: a.page_name == STAGE_ENROLL)

    enter_password(a, "12345678", "12345679")
    click(qapp, a, "continue")
    assert "match" in a.status_text() and not ctl.busy()
    enter_password(a, "12345678")
    click(qapp, a, "continue", STAGE_ENROLL_REBOOT)
    assert "12345678" not in a.output_text()
    assert "one-time password received (8 characters)" in a.output_text()
    assert a.guide_position() == (1, 6)
    a._guide_go(1)
    assert a.guide_position() == (2, 6) and "Enroll MOK" in a.guide_caption.text()
    click(qapp, a, "reboot")                       # fake: moves to the next boot
    assert wait_until(qapp, lambda: not ctl.busy())
    assert wait_until(qapp, lambda: a.page_name == STAGE_INSTALL)

    click(qapp, a, "install", STAGE_INSTALL_REBOOT)
    assert not ctl.update_window.is_visible() and messages == []
    click(qapp, a, "reboot")                       # fake: moves to the next boot
    assert wait_until(qapp, lambda: not ctl.busy())
    assert wait_until(qapp, lambda: a.page_name == STAGE_REMOVE_KEY)

    enter_password(a, "abcdefgh")
    click(qapp, a, "continue", STAGE_REMOVE_REBOOT)
    assert a.page.title_label.text() == "Restart and remove the old security key"
    a._guide_go(1)
    assert "Delete MOK" in a.guide_caption.text()
    click(qapp, a, "reboot")                       # fake: moves to the next boot
    assert wait_until(qapp, lambda: not ctl.busy())
    assert wait_until(qapp, lambda: a.page_name == STAGE_FINISH)
    assert a.page.title_label.text() == "You're ready for anti-cheat games"

    a.autostart_box.setChecked(False)
    click(qapp, a, "continue")
    assert wait_until(qapp, lambda: not a.is_visible())
    assert ctl.main.current_page() == "home"
    s = load_settings(tmp_path / "settings.json")
    assert s.setup_complete
    assert not autostart_enabled(tmp_path / "autostart" / "nv-guardian.desktop")
    # Not while the window is open; once, when it's closed.
    assert ctl.main.isVisible() and not any("system tray" in m for m in messages)
    ctl.main.close()
    assert len([m for m in messages if "system tray" in m]) == 1
    ctl.open_home()
    ctl.main.close()
    assert len([m for m in messages if "system tray" in m]) == 1
    assert json.loads((d / ".fake-runs.json").read_text())["adopt"] == 1


def test_already_set_up_screen_runs_adopt(qapp, setup_env, tmp_path):
    ctl, _, d = setup_env("setup-already-fortnite")
    a = open_at(qapp, ctl, STAGE_FINISH)
    assert a.page.title_label.text() == "Your NVIDIA driver is already set up for anti-cheat games"
    assert "fortnite-on-linux" in a.page.text_label.text()
    assert "620.85.02" in a.page.text_label.text()
    a.timer_box.setChecked(False)
    click(qapp, a, "continue")
    # Taken over from fortnite-on-linux: removing it is offered, never done unasked.
    assert wait_until(qapp, lambda: a.page_name == PAGE_OLD_TOOL)
    assert a.page.title_label.text() == "Remove the old fortnite-on-linux tool?"
    assert "already backed up" in a.page.text_label.text()
    runs = json.loads((d / ".fake-runs.json").read_text())
    assert runs == {"adopt-no-timer": 1}
    assert ctl.settings.setup_complete
    assert autostart_enabled(tmp_path / "autostart" / "nv-guardian.desktop")
    click(qapp, a, "keep")
    assert not a.is_visible()
    assert json.loads((d / ".fake-runs.json").read_text()) == {"adopt-no-timer": 1}


def test_old_tool_removed_only_on_click(qapp, setup_env):
    ctl, messages, d = setup_env("setup-already-fortnite")
    a = open_at(qapp, ctl, STAGE_FINISH)
    click(qapp, a, "continue")
    assert wait_until(qapp, lambda: a.page_name == PAGE_OLD_TOOL)
    click(qapp, a, "remove")
    assert wait_until(qapp, lambda: not a.is_visible())
    runs = json.loads((d / ".fake-runs.json").read_text())
    assert runs == {"adopt": 1, "remove-old-tool": 1}
    assert json.loads((d / "status.json").read_text())["fortnite_on_linux"] is False
    assert "fortnite-on-linux was removed." in messages


def test_no_old_tool_offer_without_fortnite_on_linux(qapp, setup_env):
    ctl, _, d = setup_env("setup-already-nv-guardian")
    a = open_at(qapp, ctl, STAGE_FINISH)
    click(qapp, a, "continue")
    assert wait_until(qapp, lambda: not a.is_visible())
    assert a.page_name != PAGE_OLD_TOOL


def test_startup_opens_only_when_needed(qapp, setup_env):
    ctl, _, _ = setup_env("setup-already-nv-guardian")
    ctl.settings.setup_complete = True
    a = ctl.setup_assistant()
    a.check_on_startup()
    assert wait_until(qapp, lambda: a.result is not None)
    assert a.result.stage == STAGE_DONE and not a.is_visible() and not ctl.main.isVisible()

    ctl2, _, _ = setup_env("setup-remove-key")
    a2 = ctl2.setup_assistant()
    a2.check_on_startup()
    assert wait_until(qapp, lambda: a2.page_name == STAGE_REMOVE_KEY)
    assert a2.is_visible() and ctl2.main.current_page() == "setup"


def test_missed_key_page(qapp, setup_env):
    ctl, _, _ = setup_env("setup-key-missed")
    ctl.settings.switched_here = True
    a = open_at(qapp, ctl, STAGE_ENROLL)
    texts = [w.text() for w in a.page.findChildren(type(a.page.title_label))]
    assert any("wasn't added" in t for t in texts)


def test_cancelled_password_prompt_changes_nothing(qapp, setup_env):
    ctl, _, d = setup_env("setup-remove-key")
    (d / "mok-cleanup.exit").write_text("126\n")
    a = open_at(qapp, ctl, STAGE_REMOVE_KEY)
    enter_password(a, "12345678")
    click(qapp, a, "continue")
    assert wait_until(qapp, lambda: not ctl.busy() and "cancelled" in a.status_text())
    assert a.page_name == STAGE_REMOVE_KEY and a.page.buttons["continue"].isEnabled()
    assert a.password_fields[0].text() == ""


def test_key_still_in_use_says_what_needs_it(qapp, setup_env):
    ctl, _, d = setup_env("setup-remove-key")
    (d / "mok-cleanup.exit").write_text("49\n")
    (d / "mok-cleanup.out").write_text("@@LEFT RPM Fusion's NVIDIA driver\n@@LEFT v4l2loopback\n")
    a = open_at(qapp, ctl, STAGE_REMOVE_KEY)
    enter_password(a, "12345678")
    click(qapp, a, "continue")
    assert wait_until(qapp, lambda: not ctl.busy() and "still need it" in a.status_text())
    assert "• RPM Fusion's NVIDIA driver\n• v4l2loopback\n" in a.status_text()
    assert "Nothing was changed" in a.status_text()
    assert a.page_name == STAGE_REMOVE_KEY and a.page.buttons["continue"].isEnabled()


def test_failed_install_shows_details_and_try_again(qapp, setup_env):
    ctl, _, d = setup_env("setup-fresh")
    for name in ("status", "check", "kargs"):
        (d / f"{name}.json").write_text((d / "after-reboot-2" / f"{name}.json").read_text())
    (d / "update.exit").write_text("1\n")
    ctl.settings.switched_here = True
    a = open_at(qapp, ctl, STAGE_INSTALL)
    click(qapp, a, "install")
    assert wait_until(qapp, lambda: not ctl.busy() and a.details_visible())
    assert a.page.buttons["install"].text() == "Try again"
    assert "didn't work" in a.status_text()
    assert list(a.progress.statuses().values())[-1] == "failed"


def test_system_check_stays_until_continue(qapp, setup_env):
    from PySide6.QtTest import QTest

    ctl, _, _ = setup_env("setup-fresh")
    a = open_at(qapp, ctl, "checked")
    QTest.qWait(1500)
    assert a.page_name == "checked"
    text = " ".join(w.text() for w in a.page.findChildren(type(a.page.title_label)))
    assert "Everything looks good" in text and "Secure Boot is turned on" in text
    assert "GeForce RTX 5080" in text
    click(qapp, a, "continue", "intro")
    a.recheck()                                    # not shown twice
    assert wait_until(qapp, lambda: a.page_name == "intro")


def test_system_check_lists_only_what_passed(qapp, setup_env):
    ctl, _, d = setup_env("setup-fresh")
    check = json.loads((d / "check.json").read_text())
    for item in check["checks"]:
        if item["id"] == "tpm":
            item["status"] = "warn"
    (d / "check.json").write_text(json.dumps(check))
    a = open_at(qapp, ctl, "checked")
    text = " ".join(w.text() for w in a.page.findChildren(type(a.page.title_label)))
    assert "TPM" not in text and "Secure Boot" in text


def at_install(qapp, setup_env):
    ctl, messages, d = setup_env("setup-fresh")
    for name in ("status", "check", "kargs"):
        (d / f"{name}.json").write_text((d / "after-reboot-2" / f"{name}.json").read_text())
    ctl.settings.switched_here = True
    return ctl, messages, d, open_at(qapp, ctl, STAGE_INSTALL)


@pytest.mark.parametrize("code,words", [
    (40, "isn't available right now"), (41, "genuine"), (42, "internet connection"),
    (43, "put back the way it was"), (46, "download server had a problem")])
def test_install_that_changed_nothing_uses_plain_words(qapp, setup_env, code, words):
    ctl, _, d, a = at_install(qapp, setup_env)
    (d / "update.out").write_text("No match for argument: kernel-7.3.6-300.fc45\n")
    (d / "update.exit").write_text(f"{code}\n")
    click(qapp, a, "install")
    assert wait_until(qapp, lambda: not ctl.busy() and words in a.status_text())
    assert "No match" not in a.status_text() and "kernel" not in a.status_text()
    assert not a.details_visible() and "No match" in a.output_text()
    assert a.page.buttons["install"].text() == "Try again"
    assert ctl.settings.waiting_for_driver is (code == 40)


def test_unavailable_driver_is_looked_for_again(qapp, setup_env, tmp_path):
    ctl, messages, d, a = at_install(qapp, setup_env)
    (d / "update.exit").write_text("40\n")
    click(qapp, a, "install")
    assert wait_until(qapp, lambda: not ctl.busy() and ctl.settings.waiting_for_driver)
    assert load_settings(tmp_path / "settings.json").waiting_for_driver   # survives a restart
    assert autostart_enabled(tmp_path / "autostart" / "nv-guardian.desktop")
    assert ctl._ready_timer.isActive()
    for answer in ('{"can_install": false}', '{"can_install": null}', "garbage"):
        (d / "can-install.json").write_text(answer)
        ctl.look_for_driver()
        assert messages == [] and ctl.settings.waiting_for_driver
    (d / "can-install.json").write_text('{"can_install": true}')
    ctl.look_for_driver()
    assert len(messages) == 1 and "available now" in messages[0]
    assert not ctl.settings.waiting_for_driver and not ctl._ready_timer.isActive()


def test_update_page_when_nothing_was_changed(qapp, setup_env):
    ctl, messages, d = setup_env("update-fails")
    (d / "update.exit").write_text("41\n")
    assert ctl.open_update_window()
    ctl.start_update()
    assert wait_until(qapp, lambda: not ctl.busy() and not ctl.update_window.running)
    assert "genuine" in ctl.update_window.result_label.text()
    assert not ctl.update_window.details_visible()


def test_update_without_its_kernel_is_never_offered():
    from nv_guardian.models import AvailableInfo

    d = {"update_available": True, "available_driver": "1", "available_kernel": "2"}
    assert AvailableInfo.from_dict(d).has_update
    assert AvailableInfo.from_dict({**d, "kernel_available": True}).has_update
    assert not AvailableInfo.from_dict({**d, "kernel_available": False}).has_update


def test_system_check_names_an_intel_iommu_that_is_still_off(qapp, setup_env):
    ctl, _, d = setup_env("setup-fresh")
    check = json.loads((d / "check.json").read_text())
    iommu_is(check["checks"], "warn")
    (d / "check.json").write_text(json.dumps(check))
    a = open_at(qapp, ctl, PAGE_CHECKED)
    labels = " ".join(w.text() for w in a.page.findChildren(type(a.page.title_label)))
    assert CHECKED_IOMMU_LATER in labels and "(IOMMU) is turned on" not in labels
    click(qapp, a, "continue")
    assert wait_until(qapp, lambda: a.page_name not in (PAGE_CHECKED, STAGE_FIRMWARE))


def test_firmware_and_unsupported_pages(qapp, setup_env):
    ctl, _, _ = setup_env("setup-firmware")
    a = open_at(qapp, ctl, STAGE_FIRMWARE)
    assert "recheck" in a.page.buttons
    ctl2, _, _ = setup_env("setup-unsupported-gpu")
    a2 = open_at(qapp, ctl2, STAGE_UNSUPPORTED)
    assert "recheck" not in a2.page.buttons
    labels = " ".join(w.text() for w in a2.page.findChildren(type(a2.page.title_label)))
    assert "(GeForce GTX 1080) isn't supported. It's too old" in labels
    assert "GeForce GTX 16 series, RTX 20 series or newer" in labels


@pytest.mark.parametrize("name, supported", [
    # The oldest supported generation and the last unsupported one, then the rest.
    ("TU117 [GeForce GTX 1650]", True), ("TU116 [GeForce GTX 1660]", True), ("TU106 [GeForce RTX 2060]", True),
    ("GV100 [TITAN V]", False), ("GP102 [GeForce GTX 1080 Ti]", False), ("GP108 [GeForce GT 1030]", False),
    ("GA102 [GeForce RTX 3090]", True), ("AD102 [GeForce RTX 4090]", True), ("GB203 [GeForce RTX 5080]", True),
    ("GH100 [H100]", True), ("GR100", True), ("TU117M [GeForce MX450]", True),
    ("GM107 [GeForce GTX 750 Ti]", False), ("GK104 [GeForce GTX 680]", False), ("GF100 [GeForce GTX 480]", False),
    ("GT200 [GeForce GTX 280]", False), ("G92 [GeForce 9800 GT]", False), ("G80 [GeForce 8800 GTX]", False),
    ("G70 [GeForce 7800 GTX]", False), ("C61 [GeForce 7025 / nForce 630a]", False),
    ("C79 [GeForce 9400M]", False), ("MCP89 [GeForce 320M]", False), ("NV43 [GeForce 6600]", False),
    ("Device", None)])
def test_which_cards_are_supported(name, supported):
    line = f"01:00.0 VGA compatible controller [0300]: NVIDIA Corporation {name} [10de:1234] (rev a1)"
    assert [g.supported for g in parse_lspci(line)] == [supported]


def test_phone_steps_inline_with_large_text_fallback(qapp, setup_env, monkeypatch):
    import nv_guardian.ui.setup_assistant as sa
    from PySide6.QtWidgets import QApplication, QLabel

    monkeypatch.setattr(sa, "qr_pixmap", lambda text: None)
    ctl, _, d = setup_env("setup-fresh")
    for f in (d / "after-setup").iterdir():
        (d / f.name).write_text(f.read_text())
    ctl.settings.switched_here = True
    a = open_at(qapp, ctl, STAGE_ENROLL_REBOOT)
    click(qapp, a, "phone")
    panel = a.phone_panel
    assert panel is not None and panel.property("has_qr") is False
    assert panel.isVisibleTo(ctl.main) and a._guide_box.isHidden()
    assert any("Enroll MOK" in w.text() for w in panel.findChildren(QLabel))
    assert [w for w in QApplication.topLevelWidgets() if w.isVisible()] == [ctl.main]
    click(qapp, a, "phone")                            # "Back to the pictures"
    assert panel.isHidden() and not a._guide_box.isHidden()


def test_compatibility_page_opens_assistant(qapp, setup_env):
    ctl, _, _ = setup_env("setup-incomplete")
    ctl.open_readiness()
    ctl.compat.setup_button.click()
    assert ctl.assistant.is_visible() and ctl.main.current_page() == "setup"


# ---- wording rule on the assistant's screens ----------------------------------------------

FORBIDDEN = ("check-update", "nv-guardian-cli", "mok", "kargs", "polkit", "pkexec", "exit code",
             "initramfs", "skopeo", "akmod", "adopt", ".json", "@@progress",
             "fc45", "x86_64", "nvidia guardian")
ASKED_FOR = ("MOK Manager timeout:",)  # the name is wanted here
QUOTED = re.compile(r"“[^”]*”")  # exact words on the blue screen, e.g. “Enroll MOK”


def visible_texts(a):
    from PySide6.QtWidgets import QCheckBox, QLabel, QPushButton

    out = []
    for cls in (QLabel, QPushButton, QCheckBox):
        for w in a.widget.findChildren(cls):
            if w.isVisibleTo(a.widget) and not a.output_view.isAncestorOf(w):
                out.append(QUOTED.sub("", w.text()))
    out.append(a.widget.window().windowTitle())
    if a.progress is not None:
        out += list(a.progress.statuses())
    return out


@pytest.mark.parametrize("name,after", [
    ("setup-fresh", ""), ("setup-fresh", "after-reboot-1"), ("setup-fresh", "after-setup"),
    ("setup-fresh", "after-reboot-2"), ("setup-fresh", "after-update"),
    ("setup-fresh", "after-reboot-3"), ("setup-fresh", "after-mok-cleanup"),
    ("setup-fresh", "after-reboot-4"), ("setup-key-missed", ""), ("setup-already-fortnite", ""),
    ("setup-unsupported-gpu", ""), ("setup-firmware", ""), ("setup-atomic", ""),
    ("setup-incomplete", ""),
])
def test_no_internal_names_in_assistant(qapp, setup_env, name, after):
    ctl, _, d = setup_env(name)
    if after:
        for f in (d / after).iterdir():
            (d / f.name).write_text(f.read_text())
        ctl.settings.switched_here = True
    a = open_at(qapp, ctl)
    pages = [a.page_name]
    texts = visible_texts(a)
    if a.page_name == "checked":
        click(qapp, a, "continue", "intro")
        texts += visible_texts(a)
    if a.page_name == "intro":
        click(qapp, a, "continue")
        assert wait_until(qapp, lambda: a.page_name != "intro")
        texts += visible_texts(a)
    if a.page_name in (STAGE_ENROLL_REBOOT, STAGE_REMOVE_REBOOT):
        for _ in range(5):
            a._guide_go(1)
            texts += visible_texts(a)
    bad = [t for t in texts if t not in ASKED_FOR and any(f in t.lower() for f in FORBIDDEN)]
    assert bad == [], (pages, bad)
