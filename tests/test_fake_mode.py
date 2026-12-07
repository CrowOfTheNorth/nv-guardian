# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""A fake run never sends anything to the real desktop."""

import os

import pytest
from conftest import SCENARIOS, wait_until

from nv_guardian.backend import make_backend
from nv_guardian.controller import AppController
from nv_guardian.ui.main_window import MainWindow
from nv_guardian.ui.notifications import NotificationManager
from nv_guardian.ui.tray import TrayIcon


@pytest.fixture
def notify_send(fake_machine):
    """A notify-send that notes every call. Returns the file it writes."""
    calls = fake_machine / "calls"
    tool = os.path.join(os.environ["PATH"], "notify-send")
    with open(tool, "w") as fh:
        fh.write(f'#!/bin/sh\necho "$@" >> "{calls}"\n')
    os.chmod(tool, 0o755)
    return calls


@pytest.mark.parametrize("name", SCENARIOS)
def test_no_notification_leaves_a_fake_run(qapp, scenario, notify_send, name):
    folder = scenario(name)
    main, sent = MainWindow(), []
    notes = NotificationManager()
    assert notes._use_notify_send
    notes.fallback = lambda *a: sent.append(a)
    ctl = AppController(make_backend(str(folder)), TrayIcon(), notes, main,
                        settings_file=folder / "settings.json", autostart_file=folder / "a.desktop")
    ctl.message.connect(notes.notify)
    ctl.start()
    assert wait_until(qapp, lambda: ctl.snapshot is not None)
    ctl.maybe_prompt(manual=True)
    notes.notify("title", "text")
    notes.notify_action("title", "text", "Repair now", lambda: None, urgent=True)
    notes.show_update_available("text", 1, lambda _r: None)
    wait_until(qapp, notify_send.exists, timeout=0.2)
    ctl.stop()
    assert not notify_send.exists() and sent == []


def test_the_stand_in_would_notice(qapp, notify_send):
    NotificationManager().notify("title", "text")
    assert wait_until(qapp, notify_send.exists)
