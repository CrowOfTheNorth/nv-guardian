# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""The Driver update page while it repairs, waits for an answer and is done."""

import re
import shutil
from pathlib import Path

import pytest

from conftest import FIXTURES, wait_until
from nv_guardian.backend import parse_progress
from nv_guardian.constants import (
    EXIT_NO_COPY,
    NO_COPY_ANYWAY,
    NO_COPY_QUESTION,
    NO_COPY_REPAIR_ANYWAY,
    NO_COPY_REPAIR_QUESTION,
    NO_COPY_REPAIR_STOPPED,
    NO_COPY_SHORT,
)
from nv_guardian.ui.notifications import NotificationManager, action_args
from nv_guardian.ui.progress import STEP_COMPLETED, STEP_IN_PROGRESS, STEP_PAUSED, STEP_SKIPPED, WAITING_TEXT, ProgressPanel
from nv_guardian.ui.update_page import (
    END_FAILED,
    END_REBOOT,
    END_WAITING,
    INSTALLED_TITLE,
    REPAIR_NOTE,
    REPAIR_RUNNING_TITLE,
    REPAIR_TITLE,
    WHAT_INSTALLED_TITLE,
)
from test_controller import FORBIDDEN, app_env, run_update  # noqa: F401  (app_env is a fixture)

REPAIR_LABEL = "Repair and update to 625.12.04"
UNDO_STEP = "Undoing an earlier update that was cut off"


def shown(w):
    return not w.isHidden()


def record(page):
    """(title, "Step N of M", rows) after every progress line."""
    seen, orig = [], page.on_progress

    def on_progress(p):
        orig(p)
        seen.append((page.header_label.text(), page._progress_box.step_label.text(), len(page.step_statuses())))
    page.on_progress = on_progress
    return seen


def counts(seen):
    return [tuple(map(int, re.match(r"Step (\d+) of (\d+):", text).groups())) for _, text, _ in seen]


def progress_lines(name, file="update.out"):
    return [p for p in map(parse_progress, (FIXTURES / name / file).read_text().splitlines()) if p]


# ---- the repair ---------------------------------------------------------------

def test_home_has_one_button(app_env):  # noqa: F811
    ctl, _, notes, *_ = app_env("update-interrupted")
    assert shown(ctl.home.repair_button) and ctl.home.repair_button.text() == REPAIR_LABEL
    assert ctl.home.update_card.isHidden()
    assert notes.shown == []  # no second popup for the same update


def test_repair_from_start_to_finish(qapp, app_env):  # noqa: F811
    ctl, _, _, page, _, _ = app_env("update-interrupted")
    ctl.home.repair_button.click()
    assert ctl.busy() and page.header_label.text() == REPAIR_RUNNING_TITLE
    assert shown(page.versions_label) and page.versions_label.text() == "620.85.02 → 625.12.04"
    assert "7.4.2-200" in page.builds_label.text()
    assert wait_until(qapp, lambda: "RTX 5080" in page.builds_label.text())  # even if it's found out late
    assert page.subtitle_label.text() == REPAIR_NOTE and shown(page.subtitle_label)
    assert shown(page._update_box) and "625.12.04" in page.what_label.text()
    assert wait_until(qapp, lambda: not ctl.busy())
    assert page.end_state == END_REBOOT
    assert page.header_label.text() == "Update installed. Restart to finish."
    assert UNDO_STEP in page.step_statuses() and len(page.step_statuses()) == 12
    # The status afterwards no longer needs a repair; the page keeps the result.
    assert wait_until(qapp, lambda: page.what_title.text() == WHAT_INSTALLED_TITLE)
    assert ctl.home.recovery_card.isHidden()
    assert ctl.open_update_window() and page.header_label.text() == "Update installed. Restart to finish."


def test_repair_page_waits_for_the_button(app_env):  # noqa: F811
    """From the tray, the sidebar or a click on the notification: nothing starts by itself."""
    ctl, _, notes, page, _, _ = app_env("update-interrupted")
    title, _, label, callback, urgent = notes.actions[0]
    assert (title, label, urgent) == ("NVIDIA driver needs repair", "Repair now", True)
    notes.on_click()
    assert page.is_visible() and not ctl.busy()
    assert page.header_label.text() == REPAIR_TITLE and page.update_button.text() == REPAIR_LABEL
    assert page.skip_button.isHidden()


def test_failed_repair_says_so(qapp, app_env):  # noqa: F811
    ctl, _, _, page, _, d = app_env("update-interrupted")
    (d / "update.exit").write_text("1\n")
    (d / "update.out").write_text("@@PROGRESS 1 11 Checking the Universal Blue security key\n")
    ctl.home.repair_button.click()
    assert wait_until(qapp, lambda: not ctl.busy())
    assert page.end_state == END_FAILED and page.header_label.text() == REPAIR_TITLE
    assert page.skip_button.isHidden() and shown(page.update_button)


def test_repair_without_a_known_version(qapp, app_env):  # noqa: F811
    """Offline, or the available driver is the one that's there: no made-up versions."""
    ctl, _, _, page, _, d = app_env("update-interrupted")
    shutil.copyfile(FIXTURES / "up-to-date" / "available.json", d / "available.json")
    ctl.refresh()
    assert wait_until(qapp, lambda: ctl.home.repair_button.text() == "Repair now")
    assert ctl.open_update_window() and page.header_label.text() == REPAIR_TITLE
    assert page.update_button.text() == "Repair now"
    assert page.versions_label.isHidden() and page.builds_label.isHidden() and page._update_box.isHidden()


# ---- the count and the list are the same --------------------------------------

@pytest.mark.parametrize("name, total, expected", [("update-available", 11, 0), ("update-interrupted", 12, 1)])
def test_count_matches_the_list(qapp, name, total, expected):
    panel, bar = ProgressPanel(), []
    panel.reset(expected=expected)
    for row, p in enumerate(progress_lines(name), 1):
        panel.on_progress(p)
        assert panel.step_label.text() == f"Step {row} of {total}: {p.message}"
        bar.append(panel.bar.value())
    assert row == total == len(panel.statuses()) and bar == sorted(bar)


def test_count_on_the_page(qapp, app_env):  # noqa: F811
    ctl, _, _, page, _, _ = app_env("update-interrupted")
    ctl.runner.progress.disconnect()
    lines = progress_lines("update-interrupted")
    ctl.open_update_window()
    page.begin_update()
    seen = record(page)
    for p in lines:
        page.on_progress(p)
    assert counts(seen) == [(n, 12) for n in range(1, 13)] and [s[2] for s in seen] == list(range(1, 13))
    assert {s[0] for s in seen} == {REPAIR_RUNNING_TITLE}
    page.finish(1)


# ---- waiting for an answer -----------------------------------------------------

def test_waiting_for_a_choice(qapp, app_env):  # noqa: F811
    ctl, _, notes, page, _, _ = app_env("update-no-copy")
    ctl.open_update_window()
    run_update(qapp, ctl)
    box = page._progress_box
    assert page.end_state == END_WAITING and page.result_label.text() == NO_COPY_QUESTION
    assert box.step_label.text() == WAITING_TEXT and box.bar.text() == "Paused"
    assert page.step_statuses()["Downloading the new driver"] == STEP_PAUSED
    rows = [box._steps_box.itemAt(i).widget().text() for i in range(box._steps_box.count())]
    assert rows[-1].endswith("Downloading the new driver (paused)")
    ctl.main.show_page("home")
    assert ctl.open_update_window() and page.result_label.text() == NO_COPY_QUESTION  # still asking
    page.anyway_button.click()
    assert box.bar.format() == "%p%"
    assert wait_until(qapp, lambda: not ctl.busy())
    assert page.end_state == END_REBOOT and STEP_PAUSED not in page.step_statuses().values()


def test_waiting_in_a_repair(qapp, app_env):  # noqa: F811
    ctl, _, _, page, _, d = app_env("update-interrupted")
    undo = (d / "update.out").read_text().split("@@PROGRESS 3 ")[0]
    (d / "update.out").write_text(undo)
    (d / "update.exit").write_text(f"{EXIT_NO_COPY}\n")
    ctl.home.repair_button.click()
    assert wait_until(qapp, lambda: not ctl.busy())
    assert page.end_state == END_WAITING and page.header_label.text() == REPAIR_RUNNING_TITLE
    assert page.result_label.text() == NO_COPY_REPAIR_QUESTION
    assert page.anyway_button.text() == NO_COPY_REPAIR_ANYWAY == "Repair without a way back"
    page.not_now_button.click()
    assert page.result_label.text() == NO_COPY_REPAIR_STOPPED
    assert page.header_label.text() == REPAIR_TITLE and page._progress_box.isHidden()
    assert page.update_button.text() == REPAIR_LABEL


def test_waiting_out_of_sight_notifies(qapp, app_env):  # noqa: F811
    ctl, _, notes, page, _, _ = app_env("update-no-copy")
    ctl.open_update_window()
    assert ctl.start_update()
    ctl.main.hide()
    assert wait_until(qapp, lambda: not ctl.busy())
    title, body, label, callback, _ = notes.actions[-1]
    assert (body, label) == (NO_COPY_SHORT, "Show") and "waiting for your choice" in title
    callback()
    assert page.is_visible() and shown(page.not_now_button)


COPY_STEP = "Saving a copy of your current driver"


def rows(page):
    box = page._progress_box._steps_box
    return [box.itemAt(i).widget().text() for i in range(box.count())]


@pytest.mark.parametrize("name", ["update-no-copy", "update-interrupted"])
def test_without_a_way_back_never_claims_a_copy(qapp, app_env, name):  # noqa: F811
    ctl, _, _, page, _, d = app_env(name)
    if name == "update-interrupted":  # the same question in a repair
        (d / "update.out").write_text((d / "update.out").read_text().split("@@PROGRESS 3 ")[0])
        (d / "update.exit").write_text(f"{EXIT_NO_COPY}\n")
        shutil.copyfile(FIXTURES / "update-no-copy" / "update-without-copy.out", d / "update-without-copy.out")
        (d / "update-without-copy.exit").write_text("20\n")
    ctl.open_update_window()
    run_update(qapp, ctl)
    assert page.anyway_button.text() == (NO_COPY_ANYWAY if name == "update-no-copy" else NO_COPY_REPAIR_ANYWAY)
    page.anyway_button.click()
    assert wait_until(qapp, lambda: not ctl.busy())
    assert page.end_state == END_REBOOT and page.header_label.text() == INSTALLED_TITLE
    assert page.step_statuses()[COPY_STEP] == STEP_SKIPPED
    row = next(r for r in rows(page) if COPY_STEP in r)
    assert "○" in row and "●" not in row and row.endswith(f"{COPY_STEP} (skipped, no copy available)")
    assert page._progress_box.step_label.text() == "Finished."


def test_a_copy_that_turns_out_useless_loses_its_dot(qapp):
    """It was saved, but a later test says it can't be put back."""
    panel = ProgressPanel()
    for line in (f"@@PROGRESS 4 11 {COPY_STEP}", "@@PROGRESS 5 11 Getting the matching Fedora kernel",
                 f"@@PROGRESS-SKIP 4 11 {COPY_STEP}\tno copy available"):
        panel.on_progress(parse_progress(line))
    assert list(panel.statuses().values()) == [STEP_SKIPPED, STEP_IN_PROGRESS]
    panel.finish(True)
    assert list(panel.statuses().values()) == [STEP_SKIPPED, STEP_COMPLETED]


# ---- done -----------------------------------------------------------------------

@pytest.mark.parametrize("name", ["update-available", "held-20-days"])
def test_done_says_what_was_installed(qapp, app_env, name):  # noqa: F811
    ctl, _, _, page, _, _ = app_env(name)
    ctl.open_update_window()
    run_update(qapp, ctl)
    assert page._update_box.isHidden() or page.what_title.text() == WHAT_INSTALLED_TITLE
    assert wait_until(qapp, lambda: page.what_title.text() == WHAT_INSTALLED_TITLE)
    assert page.what_label.text() == ("NVIDIA 625.12.04, signed by Universal Blue, "
                                      "together with a Linux system update.")
    assert "After the restart:  NVIDIA 625.12.04" in page.builds_label.text()
    assert page.held_label.isHidden() and shown(page._update_box)
    assert page.header_label.text() == INSTALLED_TITLE == "Update installed. Restart to finish."
    assert shown(page.versions_label) and page.versions_label.text() == "620.85.02 → 625.12.04"


def test_summary_is_the_status_not_the_offer(qapp, app_env):  # noqa: F811
    """Whatever was offered: only what the status reports counts as installed."""
    ctl, _, _, page, _, d = app_env("update-available")
    patch = d / "after-update" / "status.patch.json"
    patch.write_text(patch.read_text().replace("625.12.04", "625.99.01"))
    ctl.open_update_window()
    run_update(qapp, ctl)
    assert wait_until(qapp, lambda: page.what_title.text() == WHAT_INSTALLED_TITLE)
    assert "625.99.01" in page.what_label.text() and page.notes_label.isHidden()


# ---- notifications --------------------------------------------------------------

def test_restored_offers_the_update_once(qapp, app_env):  # noqa: F811
    from nv_guardian.snapshot import RECOVERED
    from test_update_rollback import AT, set_status

    ctl, _, notes, _, messages, d = app_env("up-to-date")
    set_status(d, recovery={"result": "restored", "at": AT, "left": []})
    shutil.copyfile(FIXTURES / "update-available" / "available.json", d / "available.json")
    ctl.refresh()
    assert wait_until(qapp, lambda: notes.actions)
    assert [(a[1], a[2], a[4]) for a in notes.actions] == [(RECOVERED, "View update", False)]
    assert notes.shown == [] and messages == []


def test_check_during_a_repair_points_to_the_repair(qapp, app_env):  # noqa: F811
    ctl, _, notes, _, messages, _ = app_env("update-interrupted")
    assert ctl.check_now() and wait_until(qapp, lambda: len(notes.actions) == 2)
    assert notes.actions[1][2] == "Repair now" and notes.shown == [] and messages == []


def fake_notify_send(tmp_path, monkeypatch, body):
    script = tmp_path / "bin" / "notify-send"
    script.parent.mkdir()
    script.write_text("#!/bin/sh\n" + body)
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{script.parent}:/usr/bin:/bin")


@pytest.mark.parametrize("body, clicked, fell_back", [
    ("echo open\n", True, False), ("echo default\n", True, False), ("exit 0\n", False, False), ("exit 1\n", False, True), (None, False, True)])
def test_action_button(qapp, tmp_path, monkeypatch, body, clicked, fell_back):
    if body is None:
        monkeypatch.setenv("PATH", str(tmp_path))  # gone since the app started
    else:
        fake_notify_send(tmp_path, monkeypatch, body)
    nm, clicks, plain = NotificationManager(use_notify_send=True), [], []
    nm.fallback = lambda *a: plain.append(a)
    nm.notify_action("T", "B", "Repair now", lambda: clicks.append(1))
    assert wait_until(qapp, lambda: nm._action_proc is None)
    assert (bool(clicks), bool(plain)) == (clicked, fell_back)


def test_action_args():
    args = action_args("T", "B", "/i.png", "Repair now", urgent=True)
    # Plasma draws no button for "default", only for other names.
    assert [a for a in args if a.endswith("=Repair now")] == ["open=Repair now", "default=Repair now"]
    assert args[args.index("--urgency") + 1] == "critical"


# ---- words ------------------------------------------------------------------------

def test_no_reboot_in_what_users_read():
    """"Restart", for people coming from Windows. “Reboot” only quotes the blue screen."""
    import ast

    found = []
    for path in (Path(__file__).resolve().parent.parent / "nv_guardian").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        skip = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)}  # docstrings
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and getattr(getattr(n.func, "value", None), "id", "") == "log":
                skip.update(id(a) for a in n.args)
        for n in ast.walk(tree):
            if (isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skip
                    and " " in n.value and "reboot" in n.value.replace("“Reboot”", "").lower()):
                found.append(f"{path.name}:{n.lineno}: {n.value}")
    assert found == []


@pytest.mark.parametrize("text", [REPAIR_TITLE, REPAIR_RUNNING_TITLE, REPAIR_NOTE, WAITING_TEXT, NO_COPY_SHORT,
                                  NO_COPY_REPAIR_QUESTION, NO_COPY_REPAIR_STOPPED])
def test_plain_words(text):
    assert not [w for w in FORBIDDEN if w in text.lower()]
