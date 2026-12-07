# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Release 16: details that follow, Fedora updates in Setup, the old tools' files,
and how long the blue screen waits."""

import pytest
from PySide6.QtWidgets import QToolTip

from conftest import wait_until
from nv_guardian.backend import HELPER_ACTIONS
from nv_guardian.models import StatusInfo
from nv_guardian.settings import load_settings
from nv_guardian.setup_stage import (
    STAGE_ENROLL_REBOOT,
    STAGE_FINISH,
    STAGE_INSTALL,
    STAGE_REMOVE_KEY,
    STAGE_REMOVE_REBOOT,
    STAGE_UPDATES_REBOOT,
)
from nv_guardian.ui import setup_assistant as sa
from nv_guardian.ui.log_view import LogView
from nv_guardian.ui.resources import tooltip
from test_phase4 import runs  # noqa: F401
from test_setup import click, open_at, setup_env  # noqa: F401


# ---- the details box -----------------------------------------------------------------------

@pytest.fixture
def view(qapp):
    v = LogView()
    v.resize(300, 120)
    yield v
    v.close()


def fill(qapp, v, n=60):
    for i in range(n):
        v.append_line(f"line {i}")
    qapp.processEvents()


def at_end(v):
    bar = v.verticalScrollBar()
    return bar.maximum() > 0 and bar.value() == bar.maximum()


def test_details_follow_also_when_opened_later(qapp, view):
    fill(qapp, view)  # folded
    view.show()
    qapp.processEvents()
    assert at_end(view)
    fill(qapp, view)
    assert at_end(view)


def test_details_stay_where_the_user_scrolled(qapp, view):
    view.show()
    fill(qapp, view)
    bar = view.verticalScrollBar()
    bar.setValue(5)
    fill(qapp, view)
    assert bar.value() == 5 and not view.following()
    view.hide()
    fill(qapp, view)
    view.show()
    qapp.processEvents()
    assert bar.value() == 5
    bar.setValue(bar.maximum())  # back at the end: follow again
    fill(qapp, view)
    assert at_end(view)
    bar.setValue(0)
    view.follow()  # a new step
    assert at_end(view)


def test_every_page_uses_it(qapp, setup_env):  # noqa: F811
    ctl, _, _ = setup_env("setup-from-nouveau")
    for v in (ctl.assistant.output_view, ctl.update_window.output_view, ctl.uninstall_page.output,
              ctl.settings_page.restore_output):
        assert isinstance(v, LogView)


# ---- Fedora updates --------------------------------------------------------------------------

@pytest.fixture
def at_updates(qapp, setup_env):  # noqa: F811
    ctl, _, d = setup_env("setup-updates-first")
    ctl.settings.switched_here = True
    a = open_at(qapp, ctl, STAGE_INSTALL)
    click(qapp, a, "install", sa.PAGE_UPDATES)
    return ctl, a, d


def texts(a):
    from PySide6.QtWidgets import QLabel
    return " ".join(w.text() for w in a.page.findChildren(QLabel))


def test_updates_install_restart_and_go_on(qapp, at_updates, tmp_path):
    ctl, a, d = at_updates
    assert "412 updates, about 729 MB to download" in texts(a) and "50 Mbit/s" in texts(a)
    assert "@@" not in a.output_text()
    assert load_settings(tmp_path / "settings.json").resume_setup and ctl.autostart_on()
    a.set_details_visible(True)
    click(qapp, a, "updates", STAGE_UPDATES_REBOOT)
    assert a.page.title_label.text() == "Restart to finish the updates"
    # Opened again before the restart, also by a new window: still the restart.
    a._restart = None
    a.recheck()
    assert wait_until(qapp, lambda: a.page_name == STAGE_UPDATES_REBOOT)
    click(qapp, a, "reboot", STAGE_INSTALL)
    assert runs(d) == {"fedora-updates": 1, "reboot": 1}


@pytest.mark.parametrize("code, words, details", [
    (42, "Check your internet connection", False), (50, "busy", False), (1, "Not all updates", True),
    (126, "cancelled", False)])
def test_updates_that_fail(qapp, at_updates, code, words, details):
    ctl, a, d = at_updates
    (d / "fedora-updates.exit").write_text(f"{code}\n")
    a.page.buttons["updates"].click()
    assert wait_until(qapp, lambda: not ctl.busy())
    assert a.page_name == sa.PAGE_UPDATES and words in a.status_text()
    assert a.details_visible() is details
    b = a.page.buttons
    assert b["updates"].isEnabled() and b["later"].isEnabled()
    assert b["updates"].text() == ("Install updates" if code == 126 else "Try again")


def test_no_updates_after_all(qapp, at_updates):
    ctl, a, d = at_updates
    (d / "fedora-updates.exit").write_text("0\n")
    import shutil
    shutil.rmtree(d / "after-fedora-updates")
    a.page.buttons["updates"].click()
    assert wait_until(qapp, lambda: not ctl.busy())
    assert a.status_text() == sa.UPDATES_NONE
    click(qapp, a, "updates", STAGE_INSTALL)


def test_size_unknown_is_not_made_up(qapp, setup_env):  # noqa: F811
    ctl, _, d = setup_env("setup-updates-first")
    ctl.settings.switched_here = True
    (d / "update.out").write_text("@@UPDATES x\n@@UPDATES 0 0 B\n")
    a = open_at(qapp, ctl, STAGE_INSTALL)
    click(qapp, a, "install", sa.PAGE_UPDATES)
    assert "to download" not in texts(a) and "Mbit" not in texts(a)


@pytest.mark.parametrize("count, size, words", [
    (1, "729 KiB", "1 update, about 729 KB to download. That takes less than a minute"),
    (412, "2 GiB", "412 updates, about 2 GB to download. That takes about 6 minutes"),
    (3, "0 B", "3 updates, already downloaded."), (3, "much", "3 updates will be installed.")])
def test_size_text(count, size, words):
    assert sa.updates_size_text(count, size).startswith(words)


def test_overview_mentions_the_updates():
    assert "missing Fedora updates, those come first" in sa.INTRO_TEXT


# ---- the old tools' files --------------------------------------------------------------------

@pytest.mark.parametrize("name, both", [("setup-already-fortnite", False), ("setup-already-both", True)])
def test_old_tool_details_list_the_files_first(qapp, setup_env, name, both):  # noqa: F811
    ctl, _, d = setup_env(name)
    a = open_at(qapp, ctl, STAGE_FINISH)
    click(qapp, a, "continue", sa.PAGE_OLD_TOOL)
    lines = a.output_text().splitlines()
    assert lines[0] == f"“Remove {'them' if both else 'it'}” deletes these files of fortnite-on-linux:"
    assert lines[1] == "    /etc/systemd/system/fortnite-on-linux-update.service"
    assert ("    /var/log/nvidia-flatpak-sync.log" in lines) is both
    assert lines.index(sa.OLD_TOOL_LOG) > lines.index("    /var/lib/fortnite-on-linux/")
    assert a.output_view.verticalScrollBar().value() == 0
    text = a.page.text_label.text()
    assert ("Their programs, timer and services are still installed" if both
            else "Its program and background timer are still installed") in text
    click(qapp, a, "remove")
    assert wait_until(qapp, lambda: not ctl.busy()) and a.output_view.following()


def test_old_tool_files_from_status():
    st = StatusInfo.from_dict({"old_tool_files": {"a": ["/x", 3, ""], "b": "no"}})
    assert st.old_tool_files == {"a": ["/x"]}
    assert StatusInfo.from_dict({"old_tool_files": []}).old_tool_files == {}


# ---- how long the blue screen waits ------------------------------------------------------------

@pytest.fixture
def at_guide(qapp, setup_env):  # noqa: F811
    ctl, _, d = setup_env("setup-remove-key")
    a = open_at(qapp, ctl, STAGE_REMOVE_KEY)
    for f in a.password_fields:
        f.setText("12345678")
    click(qapp, a, "continue", STAGE_REMOVE_REBOOT)
    return ctl, a, d


def test_default_wait_changes_nothing(qapp, at_guide):
    ctl, a, d = at_guide
    box = a.wait_box
    assert (box.minimum(), box.maximum(), box.value()) == (10, 30, 10)
    assert "about 10 seconds" in a.guide_caption.text()
    box.setValue(20)
    box.setValue(10)
    click(qapp, a, "reboot", STAGE_FINISH)
    assert runs(d) == {"mok-cleanup": 1, "reboot": 1}


def test_longer_wait_is_shown_and_set_at_the_restart(qapp, at_guide):
    ctl, a, d = at_guide
    a.wait_box.setValue(25)
    assert "about 25 seconds" in a.guide_caption.text()
    assert b"Booting in 25 seconds" in sa.guide_picture("delete", 1, 25)
    a.show_phone_steps("delete")
    a.wait_box.setValue(30)
    assert "about 30 seconds" in sa.phone_text("delete", 30) and not a.phone_panel.isHidden()
    assert runs(d) == {"mok-cleanup": 1}  # nothing before the restart
    click(qapp, a, "reboot", STAGE_FINISH)
    assert runs(d) == {"mok-cleanup": 1, "reboot-wait-30": 1, "reboot": 1}
    assert a._wait == 10  # it counts once


def test_wait_that_cannot_be_set(qapp, at_guide):
    ctl, a, d = at_guide
    (d / "reboot-wait-15.exit").write_text("1\n")
    a.wait_box.setValue(15)
    a.page.buttons["reboot"].click()
    assert wait_until(qapp, lambda: not ctl.busy())
    assert a.status_text() == sa.WAIT_FAILED and a.page_name == STAGE_REMOVE_REBOOT
    # Back to the default: an earlier try may have set it, so it's taken back.
    a.wait_box.setValue(10)
    click(qapp, a, "reboot")
    assert wait_until(qapp, lambda: "reboot-wait-10" in runs(d))


def test_wait_help(qapp, at_guide, monkeypatch):
    _, a, _ = at_guide
    shown = []
    monkeypatch.setattr(QToolTip, "showText", staticmethod(lambda pos, text, w: shown.append(text)))
    a.wait_info.click()
    assert shown == [tooltip(sa.WAIT_HELP)] == [a.wait_info.toolTip()] == [a.wait_box.toolTip()]
    assert sa.WAIT_HELP.endswith(" This only applies when you use Restart now.")


def test_long_tooltips_are_a_box(qapp, at_guide):
    _, a, _ = at_guide
    a.wait_info.click()
    tip = next(w for w in qapp.topLevelWidgets() if w.metaObject().className() == "QTipLabel")
    line = tip.fontMetrics()
    assert tip.width() < 340 < line.horizontalAdvance(sa.WAIT_HELP)
    assert tip.height() >= 3 * line.height()
    QToolTip.hideText()


def test_wait_also_when_adding_the_key(qapp, setup_env):  # noqa: F811
    ctl, _, d = setup_env("setup-fresh")
    for name in ("status", "check", "kargs"):
        (d / f"{name}.json").write_text((d / "after-setup" / f"{name}.json").read_text())
    ctl.settings.switched_here = True
    a = open_at(qapp, ctl, STAGE_ENROLL_REBOOT)
    a.wait_box.setValue(12)
    assert "about 12 seconds" in a.guide_caption.text()


def test_only_10_to_30_seconds_reach_the_helper():
    waits = {a for a in HELPER_ACTIONS if a.startswith("reboot-wait-")}
    assert waits == {f"reboot-wait-{n}" for n in range(10, 31)}


# ---- the bar while dnf installs the updates ------------------------------------------------------

def test_bar_follows_dnf(qapp, at_updates):
    """Lines as dnf5 5.4.9 prints them into a pipe."""
    ctl, a, d = at_updates
    line = "{} 100% |   0.0   B/s |   0.0   B |  00m00s\n"
    (d / "fedora-updates.out").write_text(
        "@@PROGRESS 2 3 Downloading 5 updates (2 MiB)\n" + line.format("[4/5] tzdata-0:2026f-1.fc45.noarch")
        + "@@PROGRESS 3 3 Installing the updates\n" + line.format("[5/5] Total") + "Running transaction\n"
        + "".join(line.format(f"[{n:2}/12] Upgrading x") for n in (1, 6, 3, 12)))
    (d / "fedora-updates.exit").write_text("1\n")
    seen = []
    a.progress.bar.valueChanged.connect(seen.append)
    a.page.buttons["updates"].click()
    assert wait_until(qapp, lambda: not ctl.busy())
    assert seen == [33, 66, 69, 83, 99]  # downloads don't count, never back, 100 only at the end
