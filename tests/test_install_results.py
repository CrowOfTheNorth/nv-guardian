# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""How an install's result is shown: Fedora's updates first, skipped steps, and
notifications only when the window doesn't show the result already."""

import pytest
from test_controller import app_env  # noqa: F401
from test_setup import open_at, setup_env  # noqa: F401

from conftest import wait_until
from nv_guardian.backend import parse_progress
from nv_guardian.constants import EXIT_UPDATES_FIRST, NOTHING_CHANGED_TEXT
from nv_guardian.setup_stage import STAGE_INSTALL, STAGE_INSTALL_REBOOT
from nv_guardian.ui.progress import (
    STEP_COMPLETED,
    STEP_IN_PROGRESS,
    STEP_SKIPPED,
    STEP_STOPPED,
    ProgressPanel,
    dot_colour,
)
from nv_guardian.ui.resources import status_colour
from nv_guardian.ui.setup_assistant import PAGE_UPDATES


@pytest.fixture
def at_install(qapp, setup_env):  # noqa: F811
    ctl, messages, d = setup_env("setup-fresh")
    for name in ("status", "check", "kargs"):
        (d / f"{name}.json").write_text((d / "after-reboot-2" / f"{name}.json").read_text())
    ctl.settings.switched_here = True
    titles = []
    ctl.message.connect(lambda title, _text: titles.append(title))
    return ctl, open_at(qapp, ctl, STAGE_INSTALL), titles, d


def stop_for_updates(d):
    (d / "update.out").write_text("@@PROGRESS 2 10 Downloading the new driver\n")
    (d / "update.exit").write_text(f"{EXIT_UPDATES_FIRST}\n")


@pytest.fixture
def discover(monkeypatch):
    from PySide6.QtCore import QProcess
    started = []
    monkeypatch.setattr(QProcess, "startDetached",
                        staticmethod(lambda prog, args: (started.append([prog, *args]) or True, 1)))
    return started


def test_setup_updates_first(qapp, at_install):
    """Its own page, with the button that installs them (test_release16 has the rest)."""
    ctl, a, titles, d = at_install
    stop_for_updates(d)
    a.page.buttons["install"].click()
    assert wait_until(qapp, lambda: a.page_name == PAGE_UPDATES)
    b = a.page.buttons
    assert b["updates"].isDefault() and b["updates"].text() == "Install updates"
    assert ctl.autostart_on()  # setup carries on after the updates' restart
    assert set(b) == {"later", "updates"} and "in Discover" in a.page.text_label.text()


def test_update_page_updates_first(qapp, app_env, discover):  # noqa: F811
    ctl, _, _, page, *_, d = app_env("update-available")
    ctl.open_update_window()
    assert page.discover_button.isHidden()
    stop_for_updates(d)
    assert ctl.start_update() and wait_until(qapp, lambda: not ctl.busy())
    assert page.update_button.text() == "Check again" and not page.discover_button.isHidden()
    assert list(page.step_statuses().values()) == [STEP_STOPPED]
    page.discover_button.click()
    assert discover == [["plasma-discover", "--mode", "update"]]


def test_discover_missing_says_so(at_install, monkeypatch):
    from PySide6.QtCore import QProcess
    ctl, _, titles, _ = at_install
    monkeypatch.setattr(QProcess, "startDetached", staticmethod(lambda prog, args: (False, 0)))
    assert not ctl.open_discover_updates() and len(titles) == 1


def test_no_notification_while_setup_shows_the_result(qapp, at_install):
    ctl, a, titles, _ = at_install
    a.page.buttons["install"].click()
    assert wait_until(qapp, lambda: a.page_name == STAGE_INSTALL_REBOOT)
    assert titles == []


@pytest.mark.parametrize("hide", ["hide", "showMinimized"])
@pytest.mark.parametrize("code,title", [
    (20, "NVIDIA driver installed"), (42, "NVIDIA driver install didn't finish")])
def test_notification_says_installed_when_the_window_is_away(qapp, at_install, hide, code, title):
    ctl, a, titles, d = at_install
    (d / "update.exit").write_text(f"{code}\n")
    a.page.buttons["install"].click()
    getattr(ctl.main, hide)()
    assert wait_until(qapp, lambda: not ctl.busy())
    assert titles == [title]


def test_skipped_step(qapp):
    panel = ProgressPanel()
    for line in ("@@PROGRESS 5 10 Installing", "@@PROGRESS-SKIP 6 10 Replacing the old driver"):
        panel.on_progress(parse_progress(line))
    assert panel.statuses() == {"Installing": STEP_COMPLETED, "Replacing the old driver": STEP_SKIPPED}
    panel.on_progress(parse_progress("@@PROGRESS 7 10 Preparing"))
    panel_rows = [panel._steps_box.itemAt(i).widget().text() for i in range(3)]
    assert panel_rows[1].endswith("Replacing the old driver (skipped)")
    assert panel.statuses()["Preparing"] == STEP_IN_PROGRESS
    panel.finish(True)
    assert panel.statuses()["Replacing the old driver"] == STEP_SKIPPED


def test_uninstall_removes_only_our_package():
    """Shared packages that came as dependencies (PySide6, Qt) always stay."""
    from types import SimpleNamespace

    from test_phase4b import load_helper

    calls, installed = [], [True]

    def run(cmd, **_):
        calls.append(cmd)
        if cmd[0].endswith("dnf"):
            installed[0] = False
            return SimpleNamespace(returncode=0)
        return SimpleNamespace(returncode=0 if installed[0] else 1,
                               stdout="nv-guardian\n" if installed[0] else "")

    assert load_helper().remove_packages(run) == 0
    assert [c for c in calls if c[0].endswith("dnf")] == [
        ["/usr/bin/dnf", "remove", "-y", "--noautoremove", "nv-guardian"]]
