# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Phase 4B part 1: Flatpak runtime sync, taking over from nvidia-flatpak-sync,
the guided uninstall, About/Support, one notification style, single instance."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

from conftest import wait_until
from nv_guardian import links
from nv_guardian import uninstall as un
from nv_guardian.models import AvailableInfo, StatusInfo
from test_controller import FORBIDDEN, visible_page_texts  # noqa: F401
from test_phase4 import PW, runs, settle, started  # noqa: F401 (started is a fixture)

HELPER = Path(__file__).resolve().parent.parent / "helper" / "nv-guardian-helper"


def load_helper():
    import importlib.machinery
    import importlib.util

    loader = importlib.machinery.SourceFileLoader("ng_helper_4b", str(HELPER))
    spec = importlib.util.spec_from_loader("ng_helper_4b", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


# ---- helper -------------------------------------------------------------------------

@pytest.mark.parametrize("action,argv", [
    ("flatpak-sync", ["flatpak-sync"]),
    ("remove-old-flatpak-sync", ["remove-nvidia-flatpak-sync", "--yes"]),
    ("restore-nouveau", ["restore", "--to", "nouveau", "--yes", "--progress"]),
    ("remove-key", ["remove-key", "--password-stdin", "--yes"]),
    ("purge", ["purge", "--yes"]),
    ("purge-put-back", ["purge", "--yes", "--put-back-old-tools"]),
])
def test_helper_maps_new_actions(action, argv):
    h = load_helper()
    code, cmd = h.build_argv([action], find=lambda: "/usr/local/sbin/nv-guardian-cli")
    assert code is None and cmd == ["/usr/local/sbin/nv-guardian-cli", *argv]


def test_helper_package_names_match_gui():
    from nv_guardian.backend import PACKAGE_NAMES

    assert tuple(load_helper().PACKAGE_NAMES) == PACKAGE_NAMES


def _fake_rpm(installed):
    def run(cmd, **_kw):
        name = cmd[-1]
        ok = name in installed
        return subprocess.CompletedProcess(cmd, 0 if ok else 1, stdout=f"{name}\n" if ok else "")
    return run


class FakeSystem:
    """rpm and dnf for the helper: ``dnf_works`` decides if the package goes."""

    def __init__(self, installed, dnf_works=True, dnf_code=0):
        self.installed, self.dnf_works, self.dnf_code = set(installed), dnf_works, dnf_code
        self.dnf, self.envs = [], []

    def __call__(self, cmd, **kw):
        self.envs.append(kw.get("env"))
        if cmd[0] == "/usr/bin/dnf":
            self.dnf.append(cmd)
            if self.dnf_works:
                self.installed -= set(cmd)
            return subprocess.CompletedProcess(cmd, self.dnf_code)
        return _fake_rpm(self.installed)(cmd)


def test_remove_packages_removes_the_one_package():
    h = load_helper()
    system = FakeSystem({"nv-guardian"})
    assert h.remove_packages(system) == 0
    assert system.dnf == [["/usr/bin/dnf", "remove", "-y", "--noautoremove", "nv-guardian"]]
    # Every command gets the same fixed environment, with a full PATH.
    assert all(env == h.CLEAN_ENV for env in system.envs)
    assert h.CLEAN_ENV["PATH"] == "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin"


@pytest.mark.parametrize("dnf_code", [0, 1, 127])
def test_remove_packages_fails_when_the_package_is_still_there(capsys, monkeypatch, dnf_code):
    """Whatever dnf says; and never 126/127, which would look like a cancelled prompt."""
    h = load_helper()
    monkeypatch.setattr(h, "selinux_context", lambda: "none")
    assert h.remove_packages(FakeSystem({"nv-guardian"}, False, dnf_code)) == h.EX_FAILED == 1
    assert f"still installed: nv-guardian (dnf exit code {dnf_code})" in capsys.readouterr().err


def test_remove_packages_ok_when_gone_despite_a_dnf_error(capsys):
    h = load_helper()
    assert h.remove_packages(FakeSystem({"nv-guardian"}, True, 1)) == 0
    assert "but the package is removed" in capsys.readouterr().err


def test_remove_packages_with_none_installed_does_nothing(capsys):
    h = load_helper()
    system = FakeSystem(set())
    assert h.remove_packages(system) == 0 and system.dnf == []
    assert "nothing to remove" in capsys.readouterr().out


def test_remove_packages_takes_no_extra_arguments():
    h = load_helper()
    assert h.build_argv(["remove-packages", "x"])[0] == h.EX_USAGE
    assert h.build_argv(["remove-packages"], find=lambda: None) == (None, ["remove-packages"])


# ---- models -------------------------------------------------------------------------

def test_status_and_available_new_fields():
    st = StatusInfo.from_dict({"nvidia_flatpak_sync": True, "protected": True,
                               "old_tool_backups": ["nvidia-flatpak-sync.actions.bak", 3, ""],
                               "flatpak_sync_pending": "625.12.04"})
    assert st.nvidia_flatpak_sync and st.protected and st.flatpak_sync_pending == "625.12.04"
    assert st.old_tool_backups == ["nvidia-flatpak-sync.actions.bak"]
    assert AvailableInfo.from_dict({"flatpak_runtime_available": False}).flatpak_runtime_available is False
    assert AvailableInfo.from_dict({"flatpak_runtime_available": None}).flatpak_runtime_available is None
    assert AvailableInfo.from_dict({}).flatpak_runtime_available is None


# ---- notifications --------------------------------------------------------------------

def test_every_notification_has_name_and_logo(qapp):
    from nv_guardian.icons import best_icon_file
    from nv_guardian.ui.notifications import NotificationManager, base_args, notify_send_args

    logo = best_icon_file(128)
    sent = []
    nm = NotificationManager(icon_name=logo, launcher=lambda p, a: sent.append((p, a)) or True)
    nm._use_notify_send = True
    nm.notify("NV Guardian", "No driver update is available.")
    prog, args = sent[0]
    assert prog == "notify-send"
    assert args[:len(base_args(logo))] == base_args(logo)
    assert args[args.index("--app-name") + 1] == "NV Guardian"
    assert args[args.index("--icon") + 1] == logo and Path(logo).is_file()
    assert args[-2:] == ["NV Guardian", "No driver update is available."]
    # The update popup starts with exactly the same name/logo arguments.
    assert notify_send_args("x", 1, logo)[:len(base_args(logo))] == base_args(logo)


def test_notification_falls_back_to_tray(qapp):
    from nv_guardian.ui.notifications import NotificationManager

    nm = NotificationManager(launcher=lambda p, a: False)
    nm._use_notify_send = True
    shown = []
    nm.fallback = lambda t, b, ms: shown.append((t, b))
    nm.notify("NV Guardian", "Update check cancelled.")
    assert shown == [("NV Guardian", "Update check cancelled.")]


def test_app_sends_controller_messages_through_the_one_helper():
    src = (Path(__file__).resolve().parent.parent / "nv_guardian" / "app.py").read_text()
    assert "controller.message.connect(notifications.notify)" in src
    assert "controller.message.connect(tray.show_message)" not in src


# ---- uninstall plan ---------------------------------------------------------------------

def keys(steps):
    return [(s.key, s.action) for s in steps]


def test_plan_order_rpmfusion_with_everything():
    steps = un.plan_steps(un.Choices(un.DRIVER_RPMFUSION, remove_key=True, put_back_old_tools=True),
                          ["nv-guardian"])
    assert keys(steps) == [("driver", "restore"), ("key", "remove-key"),
                           ("system-files", "purge-put-back"), ("user-files", None),
                           ("packages", "remove-packages")]
    assert [s.password for s in steps] == [True, True, False, False, False]


def test_plan_nouveau_minimal():
    choices = un.Choices(un.DRIVER_NOUVEAU)
    assert not choices.needs_password
    assert keys(un.plan_steps(choices, [])) == [("driver", "restore-nouveau"),
                                                ("system-files", "purge"), ("user-files", None)]
    assert un.Choices(un.DRIVER_NOUVEAU, remove_key=True).needs_password


def test_summary_mentions_key_kept_by_default():
    lines = un.summary_lines(un.Choices(), [], [])
    assert any("Keep the Universal Blue security key (harmless)" in line for line in lines)
    assert lines[-1] == "Then restart your computer to finish."


def test_changed_lines_only_real_ones():
    out = ["==> Restored.", "    removed: /etc/dnf/protected.d/nv-guardian.conf",
           "    changed: /etc/dnf/dnf.conf (the hold on kernel and NVIDIA packages is removed)",
           "    put back: /etc/dnf/repos.override.d/80-fortnite-on-linux.repo", "removing akmod"]
    assert un.changed_lines(out) == [
        "removed: /etc/dnf/protected.d/nv-guardian.conf",
        "changed: /etc/dnf/dnf.conf (the hold on kernel and NVIDIA packages is removed)",
        "put back: /etc/dnf/repos.override.d/80-fortnite-on-linux.repo"]


def test_remove_user_files(tmp_path):
    cfg = tmp_path / "config" / "nv-guardian"
    cfg.mkdir(parents=True)
    (cfg / "settings.json").write_text("{}")
    (cfg / "other.txt").write_text("keep")
    auto = tmp_path / "autostart" / "nv-guardian.desktop"
    auto.parent.mkdir()
    auto.write_text("[Desktop Entry]")
    logs = tmp_path / "state" / "nv-guardian"
    logs.mkdir(parents=True)
    for n in ("guardian.log", "guardian.log.1"):
        (logs / n).write_text("x")
    cache = tmp_path / "cache" / "nv-guardian"
    (cache / "sub").mkdir(parents=True)
    wrong = tmp_path / "cache" / "something-else"
    wrong.mkdir()
    targets = un.user_file_targets(cfg / "settings.json", auto, logs / "guardian.log", cache)
    removed, errors = un.remove_user_files(targets + [wrong], [cfg, logs])
    assert not (cfg / "settings.json").exists() and not auto.exists() and not cache.exists()
    assert not logs.exists()                       # emptied, so removed
    assert (cfg / "other.txt").exists()            # not ours: the folder stays
    assert wrong.exists() and errors and "left alone" in errors[0]
    assert f"{logs}/" in removed and str(auto) in removed


# ---- Flatpak in the app ---------------------------------------------------------------------

def test_flatpak_fix_now(qapp, started):
    from nv_guardian.ui.pages import FLATPAK_DONE

    ctl, d = started("flatpak-runtime-behind")
    ctl.open_readiness()
    settle(qapp, ctl)
    page = ctl.compat
    assert page.flatpak_box.isVisibleTo(ctl.main)
    assert any("Flatpak graphics runtime matches your driver" in line for line in page.lines())
    page.flatpak_button.click()
    settle(qapp, ctl)
    assert runs(d) == {"flatpak-sync": 1}
    assert page.flatpak_status.text() == FLATPAK_DONE
    assert all(line.startswith("✔") for line in page.lines())


def test_no_flatpak_box_when_runtime_matches(qapp, started):
    ctl, _ = started("up-to-date")
    ctl.open_readiness()
    settle(qapp, ctl)
    assert not ctl.compat.flatpak_box.isVisibleTo(ctl.main)


def test_update_page_warns_when_flathub_lacks_the_runtime(qapp, started):
    from nv_guardian.ui.update_page import FLATPAK_RUNTIME_MISSING

    ctl, _ = started("update-no-flatpak-runtime")
    assert ctl.open_update_window()
    page = ctl.update_window
    assert page.flatpak_label.text() == FLATPAK_RUNTIME_MISSING
    assert page.flatpak_label.isVisibleTo(ctl.main)
    assert page.update_button.isEnabled()  # never blocks the update


def test_update_page_no_warning_normally(qapp, started):
    ctl, _ = started("update-available")
    ctl.open_update_window()
    assert not ctl.update_window.flatpak_label.isVisibleTo(ctl.main)


def test_take_over_then_remove_nvidia_flatpak_sync(qapp, started):
    from nv_guardian.controller import TAKE_OVER_DONE
    from nv_guardian.ui.pages import OLD_FLATPAK_DONE, TAKE_OVER_FLATPAK_BUTTON

    ctl, d = started("old-flatpak-sync")
    ctl.open_settings()
    settle(qapp, ctl)
    page = ctl.settings_page
    assert page.old_flatpak_card.isVisibleTo(ctl.main)
    assert page.old_flatpak_button.text() == TAKE_OVER_FLATPAK_BUTTON
    page.old_flatpak_button.click()
    settle(qapp, ctl)
    assert runs(d) == {"adopt": 1}  # the daily check was on, so it stays on
    assert page.old_flatpak_status.text() == TAKE_OVER_DONE
    assert ctl.offers_old_flatpak() == "remove"
    page.old_flatpak_button.click()
    settle(qapp, ctl)
    assert runs(d) == {"adopt": 1, "remove-old-flatpak-sync": 1}
    assert page.old_flatpak_status.text() == OLD_FLATPAK_DONE
    assert ctl.offers_old_flatpak() == ""


def test_take_over_keeps_daily_check_off(qapp, started):
    ctl, d = started("old-flatpak-sync")
    status = json.loads((d / "status.json").read_text())
    status["check_timer"] = "disabled"
    (d / "status.json").write_text(json.dumps(status))
    ctl.refresh()
    settle(qapp, ctl)
    ctl.old_flatpak_clicked()
    settle(qapp, ctl)
    assert runs(d) == {"adopt-no-timer": 1}


# ---- setup: both old tools ---------------------------------------------------------------------

def test_setup_offers_both_old_tools(qapp, scenario, tmp_path):
    from test_setup import open_at

    from nv_guardian.ui.setup_assistant import OLD_TOOL_TITLE_BOTH, PAGE_OLD_TOOL
    from test_phase4 import make_app

    d = scenario("setup-already-both")
    ctl = make_app(qapp, d)
    try:
        messages = []
        ctl.message.connect(lambda t, b: messages.append(b))
        a = open_at(qapp, ctl)
        a.page.buttons["continue"].click()
        assert wait_until(qapp, lambda: a.page_name == PAGE_OLD_TOOL)
        assert a.page.title_label.text() == OLD_TOOL_TITLE_BOTH
        body = " ".join(w.text() for w in a.page.findChildren(type(a.page.title_label)))
        assert "fortnite-on-linux and nvidia-flatpak-sync" in body
        a.page.buttons["remove"].click()
        assert wait_until(qapp, lambda: not a.is_visible())
        settle(qapp, ctl)
        assert runs(d) == {"adopt": 1, "remove-old-tool": 1, "remove-old-flatpak-sync": 1, "check-update": 1}
        assert messages[-1] == "fortnite-on-linux and nvidia-flatpak-sync were removed."
    finally:
        ctl.stop()
        ctl.main.close()


# ---- uninstall in the app ----------------------------------------------------------------------

def open_uninstall(qapp, ctl):
    from nv_guardian.ui.main_window import PAGE_UNINSTALL

    ctl.open_settings()
    settle(qapp, ctl)
    ctl.settings_page.uninstall_button.click()
    assert ctl.main.current_page() == PAGE_UNINSTALL
    return ctl.uninstall_page


def test_uninstall_not_in_sidebar_but_about_is(qapp, started):
    ctl, _ = started("up-to-date")
    assert ctl.main.nav_texts()[-1] == "About"
    assert "Uninstall NV Guardian" not in ctl.main.nav_texts()


def test_uninstall_rpmfusion_everything(qapp, started, tmp_path):
    from nv_guardian.diagnostics import setup_file_logging

    ctl, d = started("uninstall")
    (d / "autostart.desktop").write_text("[Desktop Entry]\n")
    setup_file_logging(d / "guardian.log")
    page = open_uninstall(qapp, ctl)
    assert page.current_part() == "choose"
    assert page.rpmfusion.isChecked() and not page.remove_key.isChecked()
    assert page.put_back_box.isVisibleTo(ctl.main)  # both tools' settings were backed up
    assert page.password_box.isVisibleTo(ctl.main)
    page.remove_key.setChecked(True)
    page.put_back.setChecked(True)
    page.password_fields[0].setText(PW)
    page.password_fields[1].setText(PW)
    page.continue_button.click()
    assert page.current_part() == "summary"
    assert runs(d) == {}  # nothing changes before the summary is confirmed
    summary = " ".join(page.summary_texts())
    assert "Remove the Universal Blue security key" in summary
    assert "Put back the settings of the tools" in summary
    assert "Remove the NV Guardian programs" in summary
    page.uninstall_button.click()
    assert all(f.text() == "" for f in page.password_fields)
    assert wait_until(qapp, lambda: page.current_part() == "done")
    assert runs(d) == {"restore": 1, "remove-key": 1, "purge-put-back": 1, "remove-packages": 1}
    order = [line for line in page.output.toPlainText().splitlines() if "replaying" in line]
    assert [line.split()[3] for line in order] == ["restore", "remove-key", "purge-put-back",
                                                    "remove-packages"]
    assert all(t.startswith('<span style="color:') and "✔" in t for t in page.checklist_texts())
    removed = page.removed_list.toPlainText()
    assert "changed: /etc/dnf/dnf.conf" in removed
    assert "removed: /etc/dnf/protected.d/nv-guardian.conf" in removed
    assert "put back: /etc/dnf/repos.override.d/80-fortnite-on-linux.repo" in removed
    assert f"removed: {d / 'settings.json'}" in removed
    assert not (d / "settings.json").exists() and not (d / "autostart.desktop").exists()
    assert not (d / "guardian.log").exists()
    # Both keys were queued: both sets of blue-screen steps.
    assert "trust RPM Fusion's driver" in page.blue_steps.text()
    assert "remove the Universal Blue key" in page.blue_steps.text()
    assert ctl.uninstalled and ctl._un_password is None
    # Nothing writes the settings back afterwards.
    ctl._save_geometry()
    assert not (d / "settings.json").exists()
    texts = visible_page_texts(ctl.main)
    assert [t for t in texts if any(f in t.lower() for f in FORBIDDEN)] == []
    page.restart_button.click()
    settle(qapp, ctl)
    assert runs(d)["reboot"] == 1


def test_uninstall_nouveau_needs_no_password(qapp, started):
    ctl, d = started("uninstall")
    (d / "packages.txt").unlink()
    page = open_uninstall(qapp, ctl)
    page.nouveau.setChecked(True)
    assert not page.password_box.isVisibleTo(ctl.main)
    page.continue_button.click()
    assert "nouveau" in " ".join(page.summary_texts())
    page.uninstall_button.click()
    assert wait_until(qapp, lambda: page.current_part() == "done")
    assert runs(d) == {"restore-nouveau": 1, "purge": 1}
    assert not page.blue_steps.isVisibleTo(ctl.main)
    removed = page.removed_list.toPlainText()
    assert "removed: Flatpak runtime org.freedesktop.Platform.GL.nvidia-620-85-02 (system)" in removed


def test_uninstall_stops_when_the_driver_cant_be_restored(qapp, started):
    from nv_guardian.uninstall import NO_RPMFUSION_TEXT

    ctl, d = started("uninstall-no-rpmfusion")
    change_status(d, rpmfusion_enabled=True)  # turned off after the page was opened
    page = open_uninstall(qapp, ctl)
    for f in page.password_fields:
        f.setText(PW)
    page.continue_button.click()
    page.uninstall_button.click()
    assert wait_until(qapp, lambda: page.retry_button.isVisibleTo(ctl.main))
    settle(qapp, ctl)
    assert runs(d) == {}  # restore failed (no effects), nothing after it ran
    assert page.run_status.text() == NO_RPMFUSION_TEXT
    marks = [t.split("&nbsp;")[0] for t in page.step_texts()]
    assert "✘" in marks[0] and marks[1:] == ["–", "–"]
    assert (d / "settings.json").exists() and not ctl.uninstalled
    # Every way back starts at the choices.
    page.run_home_button.click()
    ctl.open_uninstall()
    assert page.current_part() == "choose"


def test_uninstall_password_mismatch_stays_on_choose(qapp, started):
    ctl, d = started("uninstall")
    page = open_uninstall(qapp, ctl)
    page.password_fields[0].setText(PW)
    page.password_fields[1].setText(PW + "x")
    page.continue_button.click()
    assert page.current_part() == "choose"
    assert page.choose_status.text() == "The two passwords don't match."


def test_key_option_disabled_when_key_not_enrolled(qapp, started):
    ctl, d = started("uninstall")
    status = json.loads((d / "status.json").read_text())
    status["ublue_key_enrolled"] = False
    (d / "status.json").write_text(json.dumps(status))
    ctl.refresh()
    settle(qapp, ctl)
    page = open_uninstall(qapp, ctl)
    assert not page.remove_key.isEnabled() and not page.choices().remove_key


def change_status(d, **changes):
    status = json.loads((d / "status.json").read_text())
    status.update(changes)
    (d / "status.json").write_text(json.dumps(status))


def test_uninstall_shows_a_failed_package_removal(qapp, started):
    from nv_guardian.ui.uninstall_page import FAILED_TEXT

    ctl, d = started("uninstall")
    (d / "remove-packages.out").write_text("Transaction failed\nstill installed: nv-guardian\n")
    (d / "remove-packages.exit").write_text("1\n")
    page = open_uninstall(qapp, ctl)
    page.nouveau.click()
    page.continue_button.click()
    page.uninstall_button.click()
    assert wait_until(qapp, lambda: page.retry_button.isVisibleTo(ctl.main))
    assert page.run_status.text() == FAILED_TEXT and page.current_part() == "running"
    assert "✘" in page.step_texts()[-1]
    assert page.output.isVisibleTo(ctl.main) and "still installed" in page.output.toPlainText()
    # Removed by hand in the meantime: "Try again" finishes instead of failing.
    (d / "packages.txt").unlink()
    page.retry_button.click()
    assert wait_until(qapp, lambda: page.current_part() == "done")


def test_uninstall_never_stuck_on_an_unexpected_error(qapp, started, monkeypatch):
    ctl, d = started("uninstall")
    page = open_uninstall(qapp, ctl)
    page.nouveau.click()
    page.continue_button.click()
    monkeypatch.setattr(un, "changed_lines", lambda out: 1 / 0)
    page.uninstall_button.click()
    assert wait_until(qapp, lambda: page.retry_button.isVisibleTo(ctl.main))
    assert "ZeroDivisionError" in page.output.toPlainText()


def test_step_list_is_rich_text_and_updated_in_place(qapp):
    from PySide6.QtCore import Qt

    from nv_guardian.ui.uninstall_page import UninstallPage

    page = UninstallPage()
    steps = un.plan_steps(un.Choices(un.DRIVER_NOUVEAU), ["nv-guardian"])
    page.set_steps(steps)
    labels = [page._steps_layout.itemAt(i).widget() for i in range(len(steps))]
    assert all(w.textFormat() == Qt.TextFormat.RichText for w in labels)
    steps[0].state, steps[1].state = un.DONE, un.RUNNING
    page.set_steps(steps)
    assert [page._steps_layout.itemAt(i).widget() for i in range(len(steps))] == labels
    assert "✔" in labels[0].text() and labels[1].text().startswith("…")


def test_uninstall_without_a_card_defaults_to_nouveau(qapp, started):
    ctl, d = started("setup-test-no-gpu")
    ctl.open_uninstall()
    page = ctl.uninstall_page
    assert page.nouveau.isChecked() and "recommended" in page.nouveau.text()
    assert "recommended" not in page.rpmfusion.text()
    assert not page.password_box.isVisibleTo(ctl.main)
    page.continue_button.click()
    text = " ".join(page.summary_texts())
    assert "there's none to remove" in text
    assert "Flatpak" not in text and "Remove the NVIDIA driver" not in text
    assert "security key" not in text  # not enrolled: neither kept nor removed


def test_password_only_when_the_blue_screen_needs_it(qapp, started):
    from nv_guardian.ui.uninstall_page import PASSWORD_KEY_TEXT, PASSWORD_RPMFUSION_TEXT

    ctl, _ = started("uninstall")
    page = open_uninstall(qapp, ctl)
    page.nouveau.click()
    assert not page.password_box.isVisibleTo(ctl.main)
    page.remove_key.setChecked(True)
    assert page.password_box.isVisibleTo(ctl.main)
    assert page.password_note.text() == PASSWORD_KEY_TEXT
    page.remove_key.setChecked(False)
    assert not page.password_box.isVisibleTo(ctl.main)
    page.rpmfusion.click()  # its own key has to be trusted
    assert page.password_box.isVisibleTo(ctl.main)
    assert page.password_note.text() == PASSWORD_RPMFUSION_TEXT


def test_status_arriving_late_sets_the_default_but_not_the_users_choice(qapp, started):
    ctl, d = started("uninstall")
    page = open_uninstall(qapp, ctl)
    assert page.rpmfusion.isChecked()
    change_status(d, nvidia_gpu=False)
    ctl.refresh()
    settle(qapp, ctl)
    assert page.nouveau.isChecked()
    page.rpmfusion.click()
    ctl.refresh()
    settle(qapp, ctl)
    assert page.rpmfusion.isChecked()


# ---- About / support ---------------------------------------------------------------------------

def test_links_come_from_one_constant():
    assert links.REPO_URL.startswith(f"https://github.com/{links.GITHUB_ACCOUNT}/")
    assert links.SPONSORS_URL == f"https://github.com/sponsors/{links.GITHUB_ACCOUNT}"
    assert links.ISSUES_URL == links.REPO_URL + "/issues"
    root = Path(__file__).resolve().parent.parent / "nv_guardian"
    for path in root.rglob("*.py"):
        if path.name != "links.py":
            text = re.sub(r"github\.com/(repos/)?NVIDIA|\"https://github\.com/\"", "", path.read_text(encoding="utf-8"))
            assert "github.com/" not in text, path


def test_about_page_and_support(qapp, started, monkeypatch):
    from PySide6.QtWidgets import QLabel

    from nv_guardian.ui.about_page import SUPPORT_BUTTON
    from nv_guardian.ui.main_window import PAGE_ABOUT

    ctl, _ = started("up-to-date")
    from PySide6.QtGui import QDesktopServices

    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
    ctl.navigate(PAGE_ABOUT)
    about = ctl.about
    assert about.support_button.text() == SUPPORT_BUTTON
    assert about.version_label.text().startswith("Version ")
    assert about.support_button.isEnabled() and about.repo_button.isEnabled()
    about.support_button.click()
    about.repo_button.click()
    about.issues_button.click()
    assert opened == ["https://github.com/sponsors/CrowOfTheNorth",
                      "https://github.com/CrowOfTheNorth/nv-guardian",
                      "https://github.com/CrowOfTheNorth/nv-guardian/issues"]
    ctl.open_settings()
    ctl.settings_page.support_link.linkActivated.emit("support")
    assert opened[-1] == links.SPONSORS_URL
    about.ublue_note.linkActivated.emit(links.UBLUE_URL)
    assert opened[-1] == links.UBLUE_URL
    credits = " ".join(w.text() for w in about.findChildren(QLabel))
    assert ('<a href="https://github.com/CrowOfTheNorth/nvidia-flatpak-sync">nvidia-flatpak-sync</a>: '
            "keeps Flatpak's NVIDIA runtimes in step with the driver (MIT)") in credits


def test_support_never_in_popups_tray_setup_or_uninstall():
    root = Path(__file__).resolve().parent.parent / "nv_guardian"
    for name in ("ui/tray.py", "ui/notifications.py", "ui/setup_assistant.py",
                 "ui/uninstall_page.py"):
        text = (root / name).read_text(encoding="utf-8")
        assert "Support" not in text and "SPONSORS" not in text, name


# ---- single instance ----------------------------------------------------------------------------

def test_second_start_hands_over(qapp):
    from nv_guardian.ui.single_instance import InstanceServer, send_to_running

    name = f"nv-guardian-test-{id(qapp)}"
    assert not send_to_running(name, "show")
    server = InstanceServer()
    assert server.listen(name)
    got = []
    server.command.connect(got.append)
    try:
        assert send_to_running(name, "uninstall")
        assert wait_until(qapp, lambda: got == ["uninstall"])
        assert send_to_running(name, "bogus")
        for _ in range(20):
            qapp.processEvents()
        assert got == ["uninstall"]
    finally:
        server.close()


def test_cli_flags():
    from nv_guardian.app import parse_args

    assert parse_args(["--show"]).show and parse_args(["--uninstall"]).uninstall


def test_desktop_entries():
    data = Path(__file__).resolve().parent.parent / "data"
    main = (data / "nv-guardian.desktop").read_text()
    remove = (data / "uninstall-nv-guardian.desktop").read_text()
    assert "Name=NV Guardian\n" in main and "Exec=nv-guardian --show\n" in main
    assert "Name=Uninstall NV Guardian\n" in remove
    assert "Exec=nv-guardian --uninstall\n" in remove



# ---- license ------------------------------------------------------------------------------------

def test_every_source_file_has_the_gpl_header():
    root = Path(__file__).resolve().parent.parent
    files = [*root.glob("nv_guardian/**/*.py"), *root.glob("tests/*.py"),
             *root.glob("tools/*.py"), root / "helper" / "nv-guardian-helper", root / "Makefile"]
    for path in files:
        head = path.read_text(encoding="utf-8").splitlines()[:4]
        assert "# SPDX-License-Identifier: GPL-3.0-or-later" in head, path
        assert "# SPDX-FileCopyrightText: 2026 CrowOfTheNorth" in head, path
    assert "Version 3, 29 June 2007" in (root / "LICENSE").read_text(encoding="utf-8")


def test_about_page_says_gpl():
    from nv_guardian.ui.about_page import COPYRIGHT_TEXT, LICENSE_TEXT

    assert LICENSE_TEXT == "License: GPL-3.0-or-later"
    assert COPYRIGHT_TEXT == "Copyright (C) 2026 CrowOfTheNorth"


# ---- TEST_NO_GPU ------------------------------------------------------------------------------

def test_no_gpu_without_override_is_unsupported():
    from test_setup import facts_from

    from nv_guardian.setup_stage import STAGE_UNSUPPORTED, derive_stage

    facts = facts_from("setup-test-no-gpu")
    facts.status.test_no_gpu = False
    assert derive_stage(facts).stage == STAGE_UNSUPPORTED


def test_test_mode_tag_shows(qapp, started):
    from nv_guardian.ui.main_window import TEST_MODE_TAG

    ctl, _ = started("setup-test-no-gpu")
    assert ctl.snapshot.status.test_no_gpu
    assert ctl.main.test_tag.isVisibleTo(ctl.main)
    assert ctl.main.test_tag.text() == TEST_MODE_TAG
    ctl2, _ = started("up-to-date")
    assert not ctl2.main.test_tag.isVisibleTo(ctl2.main)


# ---- packaging --------------------------------------------------------------------------------

def test_autostart_uses_installed_command_and_theme_icon(tmp_path, monkeypatch):
    from nv_guardian import icons, settings

    theme = tmp_path / "nv-guardian.png"
    assert icons.desktop_icon(theme).endswith("nv-guardian-256.png")  # a checkout
    theme.write_bytes(b"png")
    assert icons.desktop_icon(theme) == "nv-guardian"              # the RPM's theme icon
    monkeypatch.setattr(settings.shutil, "which", lambda name: "/usr/bin/nv-guardian")
    assert settings.launch_command() == "/usr/bin/nv-guardian"


def test_rpm_copy_of_the_cli_comes_first():
    from nv_guardian.constants import CLI_PATHS

    h = load_helper()
    assert tuple(str(p) for p in CLI_PATHS) == h.CLI_PATHS
    assert h.CLI_PATHS[0] == "/usr/bin/nv-guardian-cli"


def test_spec_matches_the_desktop_files():
    """Discover's Launch button opens the first .desktop file in the package."""
    root = Path(__file__).resolve().parents[1]
    assert sorted(p.name for p in (root / "data").glob("*.desktop"))[0] == "nv-guardian.desktop"


# ---- setup: queued keys and the driver's name ---------------------------------------------------

@pytest.mark.parametrize("pending, requested, stage", [
    (True, "boot-1", "enroll-reboot"),
    (None, "boot-1", "enroll-reboot"),   # only root can read the request
    (None, None, "enroll"),
    (False, None, "enroll"),
    (False, "boot-0", "enroll"),         # restarted, blue screen missed
])
def test_queued_key_moves_on_to_the_blue_screen_steps(pending, requested, stage):
    from test_setup import facts_from

    from nv_guardian.setup_stage import derive_stage

    facts = facts_from("setup-key-missed")
    facts.status.boot_id = "boot-1"
    facts.status.ublue_key_pending = pending
    facts.status.enroll_requested_boot = requested
    assert derive_stage(facts).stage == stage


@pytest.mark.parametrize("name, driver", [
    ("setup-fresh", "the RPM Fusion driver"), ("setup-test-no-gpu", "the open-source nouveau driver")])
def test_setup_names_the_real_driver(qapp, started, name, driver):
    from test_setup import facts_from

    ctl, _ = started(name)
    from nv_guardian.setup_stage import current_driver
    from nv_guardian.ui.setup_assistant import DRIVER_NAMES, INSTALL_TEXT, INTRO_TEXT

    assert DRIVER_NAMES[current_driver(facts_from(name).status)] == driver
    assert f"in place of {driver}." in INSTALL_TEXT.format(driver=driver)
    assert "Uninstall NV Guardian" in INTRO_TEXT and "later version" not in INTRO_TEXT
