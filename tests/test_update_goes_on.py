# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""A driver update goes on without the app: closing the window meanwhile, looking for
the tray, and what the app says the next time it opens."""

import json

import pytest
from PySide6.QtCore import QObject

from conftest import wait_until
from nv_guardian.constants import WAIT_TEXT
from nv_guardian.models import StatusInfo
from nv_guardian.settings import Settings, load_settings
from nv_guardian.snapshot import UNFINISHED, run_note
from nv_guardian.ui.tray_watch import LOOK_EVERY_MS, LOOK_FOR_MS, TrayWatch
from test_controller import FORBIDDEN, app_env, run_update  # noqa: F401  (app_env is a fixture)

BEGAN = "2026-12-07T09:00:00+00:00"
LATER = "2026-12-07T10:00:30+01:00"   # 30 seconds after BEGAN, in another time zone
EARLIER = "2026-12-07T09:30:00+01:00"


def set_status(d, **keys):
    data = json.loads((d / "status.json").read_text())
    data.update(keys)
    (d / "status.json").write_text(json.dumps(data))


def last_run(result, started=LATER, kind="update", driver="625.12.04"):
    return {"result": result, "kind": kind, "started": started, "at": started, "driver": driver}


def reopened(qapp, app_env, scenario="up-to-date", **status):  # noqa: F811
    """The app starts again after it was killed during an update."""
    ctl, tray, notes, window, messages, d = app_env(scenario, settings=Settings(
        setup_complete=True, update_started=BEGAN))
    set_status(d, **status)
    ctl.refresh()
    assert wait_until(qapp, lambda: not ctl.loader.is_loading())
    return ctl, notes, messages, d


# ---- the message -------------------------------------------------------------------


@pytest.mark.parametrize("result, words", [
    ("installed", "finished while NV Guardian was closed"),
    ("undone", "put everything back the way it was"),
    ("unchanged", "stopped before anything was changed"),
    ("failed", "didn't finish"),
    ("interrupted", "didn't finish"),
])
def test_says_how_it_ended(qapp, app_env, tmp_path, result, words):  # noqa: F811
    ctl, _, messages, _ = reopened(qapp, app_env, last_run=last_run(result))
    assert words in ctl.home.recovery_label.text() and not ctl.home.recovery_card.isHidden()
    assert [m for m in messages if words in m] == [ctl.home.recovery_label.text()]
    assert not ctl.home.recovery_button.isHidden() and ctl.home.repair_button.isHidden()
    ctl.refresh()
    assert wait_until(qapp, lambda: not ctl.loader.is_loading())
    assert len([m for m in messages if words in m]) == 1
    ctl.home.recovery_button.click()
    assert ctl.home.recovery_card.isHidden()
    assert load_settings(tmp_path / "settings.json").update_started is None


def test_still_running_then_done(qapp, app_env):  # noqa: F811
    ctl, _, messages, d = reopened(qapp, app_env, last_run=last_run("running"))
    assert "still running" in ctl.home.recovery_label.text()
    assert ctl.home.recovery_button.isHidden() and ctl.home.repair_button.isHidden()
    assert ctl._running_timer.isActive()
    set_status(d, last_run=last_run("installed"), reboot_required=True)
    ctl._running_timer.timeout.emit()
    assert wait_until(qapp, lambda: "Restart your computer" in ctl.home.recovery_label.text())
    assert len(messages) == 2 and "625.12.04 is installed" in messages[1]


def test_the_update_is_offered_in_the_same_notification(qapp, app_env):  # noqa: F811
    d_status = last_run("undone")
    ctl, notes, _, _ = reopened(qapp, app_env, "update-available", last_run=d_status)
    assert [a[2] for a in notes.actions] == ["View update"]


def test_a_needed_repair_comes_first(qapp, app_env, tmp_path):  # noqa: F811
    ctl, _, _, _ = reopened(qapp, app_env, last_run=last_run("failed"),
                            recovery={"result": "incomplete", "at": LATER, "left": ["x"]})
    assert ctl.home.recovery_label.text() == UNFINISHED and not ctl.home.repair_button.isHidden()
    assert load_settings(tmp_path / "settings.json").update_started is None


@pytest.mark.parametrize("run", [None, {}, "odd", last_run("installed", started=EARLIER),
                                 last_run("installed", started="odd"), last_run("installed", started="2026-12-07T12:00:00")])
def test_nothing_to_say(qapp, app_env, run):  # noqa: F811
    ctl, _, messages, _ = reopened(qapp, app_env, last_run=run)
    assert ctl.home.recovery_card.isHidden() and messages == []


def test_an_update_seen_to_its_end_isnt_told_again(qapp, app_env, tmp_path):  # noqa: F811
    ctl, _, _, _, messages, d = app_env("update-available")
    file = tmp_path / "settings.json"
    seen = []
    ctl.runner.started.connect(lambda _a: seen.append(load_settings(file).update_started))
    run_update(qapp, ctl)
    assert seen and seen[0]  # on the disk before the update began
    assert load_settings(file).update_started is None
    set_status(d, last_run=last_run("installed", started="2099-01-01T00:00:00+00:00"))
    ctl.refresh()
    assert wait_until(qapp, lambda: not ctl.loader.is_loading())
    assert ctl.home.recovery_card.isHidden()


def test_stopping_the_app_isnt_the_end_of_the_update(qapp, app_env, tmp_path):  # noqa: F811
    ctl, *_ = app_env("update-available")
    ctl.settings.update_started = BEGAN
    ctl.stop()
    ctl._on_action_finished("update", -1)
    assert ctl.settings.update_started == BEGAN


def test_texts_are_plain():
    for result in ("running", "installed", "undone", "unchanged", "failed", "interrupted"):
        for kind in ("update", "install"):
            for reboot in (True, False):
                title, text = run_note(StatusInfo(last_run=result, last_run_kind=kind, reboot_required=reboot))
                assert title and text and not any(w in (title + text).lower() for w in FORBIDDEN)
                assert ("update" in text) is (kind == "update")
    assert run_note(StatusInfo()) == ("", "") == run_note(StatusInfo(last_run="new word"))


def test_diagnostics_have_the_kept_log(qapp, app_env):  # noqa: F811
    ctl, _, _, _, _, d = app_env("update-available")
    assert "update.log" not in ctl.diagnostics_text()
    (ctl.backend.available_path.parent / "update.log").write_text("nv-guardian-cli 1.0.1\nkept line\n")
    assert "kept line" in ctl.diagnostics_text()


# ---- closing the window, and the tray ------------------------------------------------


class FakeApp:
    quits = None

    def setQuitOnLastWindowClosed(self, on):  # noqa: N802 (Qt name)
        self.quits = on


class FakeTray(QObject):
    there = False
    shows = 0

    def is_available(self):
        return self.there

    def show(self):
        self.shows += 1


@pytest.fixture
def watch(qapp):
    from nv_guardian.ui.main_window import MainWindow

    main, app, tray = MainWindow(), FakeApp(), FakeTray()
    w = TrayWatch(app, tray, main, busy=lambda: w.is_busy, open_window=main.show,
                  quit_app=lambda: w.quit.append(1))
    w.is_busy, w.quit, w.main, w.app, w.tray = False, [], main, app, tray
    yield w
    w.timer.stop()
    w.is_busy = False
    main.close()


def test_closing_without_a_tray_waits_for_the_driver(watch):
    watch.start()
    assert watch.main.isVisible()
    closed = []
    watch.main.closed.connect(lambda: closed.append(1))
    watch.is_busy = True
    assert not watch.main.close() and watch.main.isVisible() and not closed
    assert watch.main.wait_box.isVisible() and watch.main.wait_box.text() == WAIT_TEXT
    watch.main.wait_box.close()
    watch.is_busy = False
    assert watch.main.close() and closed == [1]


def test_closing_with_a_tray_only_hides(watch):
    watch.tray.there = True
    watch.start()
    assert watch.tray.shows == 1 and not watch.timer.isActive() and watch.app.quits is False
    watch.main.show()
    watch.is_busy = True
    assert watch.main.close() and not watch.main.isVisible() and watch.main.wait_box is None
    watch.main.show()
    watch.tray.there = False  # the desktop's panel crashed
    assert not watch.main.close()


def test_the_tray_comes_later(watch):
    watch.start()
    assert watch.timer.isActive() and watch.tray.shows == 0
    watch.main.close()
    assert watch.app.quits is False  # still looking: the app stays
    watch.look()
    watch.tray.there = True
    watch.look()
    assert watch.tray.shows == 1 and not watch.timer.isActive() and watch.app.quits is False
    assert watch.quit == []


@pytest.mark.parametrize("closed, busy", [(False, False), (True, False), (True, True)])
def test_the_tray_never_comes(watch, closed, busy):
    assert LOOK_FOR_MS == 120_000
    watch.start()
    if closed:
        watch.main.close()
    watch.is_busy = busy
    for _ in range(LOOK_FOR_MS // LOOK_EVERY_MS):
        assert watch.timer.isActive()
        watch.look()
    assert not watch.timer.isActive() and watch.app.quits is True
    assert watch.quit == ([1] if closed and not busy else [])
    assert watch.main.isVisible() is (not closed or busy)
