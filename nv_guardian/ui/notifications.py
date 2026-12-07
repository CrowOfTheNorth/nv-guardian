# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Update popups.

Plasma's notification server supports action buttons, so the popup is a real
desktop notification sent with ``notify-send --action`` (libnotify). It runs
in a QProcess; ``notify-send`` waits for the click and prints the chosen
action's name, which becomes an ``UpdatePromptResult``.

Notifications only have flat buttons, so "Remind me later" in the popup
snoozes for the default from Settings. **Details** (or clicking the
notification body) opens the main window's Driver update page, which has the
1 day / 3 days / 1 week choice inline. When ``notify-send`` is missing or
fails, the result is the same as Details: the Driver update page opens.

Every other notification (no update available, check results, restart
reminders, setup notices, errors) goes through ``NotificationManager.notify``, or
``notify_action`` if it has a button (an interrupted update: "Repair now").
All of them, the update popup included, are built by ``base_args``: app name
"NV Guardian" and the shield logo, so they all look the same.

``NotificationManager`` (from the archive) is still the place the controller
calls; tests use it directly with a fake presenter.
"""

from __future__ import annotations

import logging
import shutil
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QObject, QProcess

from nv_guardian.constants import APP_ID, APP_NAME

log = logging.getLogger(__name__)

ACTION_UPDATE = "update"
ACTION_LATER = "later"
ACTION_SKIP = "skip"
ACTION_DETAILS = "details"   # Details button: open the Driver update page
# A click on the notification itself. Plasma never draws a button for this name
# (libnotificationmanager/notification.cpp), so every button needs one of its own.
ACTION_BODY = "default"
ACTION_OPEN = "open"         # notify_action's button
ACTION_DISMISSED = ""        # closed without a choice

POPUP_TITLE = "NVIDIA driver update available"


@dataclass(frozen=True)
class UpdatePromptResult:
    action: str               # ACTION_UPDATE / _LATER / _SKIP / _DETAILS / _DISMISSED
    snooze_days: int | None = None


def snooze_label(days: int) -> str:
    return "1 week" if days == 7 else f"{days} day" + ("" if days == 1 else "s")


def base_args(icon: str) -> list[str]:
    """What every NV Guardian notification carries: our name and the shield logo."""
    return [
        "--app-name", APP_NAME,
        "--icon", icon,
        "--hint", f"string:desktop-entry:{APP_ID}",
    ]


def message_args(title: str, body: str, icon: str, timeout_ms: int = 8000) -> list[str]:
    """A plain notification (no buttons)."""
    return [*base_args(icon), "--urgency", "normal", "--expire-time", str(timeout_ms),
            title, body]


def action_args(title: str, body: str, icon: str, label: str, urgent: bool = False) -> list[str]:
    """One button; clicking the notification itself does the same."""
    return [*base_args(icon), "--urgency", "critical" if urgent else "normal",
            "--action", f"{ACTION_OPEN}={label}", "--action", f"{ACTION_BODY}={label}", title, body]


def notify_send_args(text: str, default_snooze_days: int, icon: str) -> list[str]:
    return [
        *base_args(icon),
        "--urgency", "normal",
        "--action", f"{ACTION_UPDATE}=Update now",
        "--action", f"{ACTION_LATER}=Remind me in {snooze_label(default_snooze_days)}",
        "--action", f"{ACTION_SKIP}=Skip this version",
        "--action", f"{ACTION_DETAILS}=Details",
        "--action", f"{ACTION_BODY}=Details",
        POPUP_TITLE,
        text,
    ]


def parse_notify_send_output(out: str) -> str:
    """notify-send prints the chosen action's name; nothing if dismissed."""
    for line in out.splitlines():
        name = line.strip()
        if name == ACTION_BODY:
            return ACTION_DETAILS
        if name in (ACTION_UPDATE, ACTION_LATER, ACTION_SKIP, ACTION_DETAILS, ACTION_OPEN):
            return name
    return ACTION_DISMISSED


class NotificationManager(QObject):
    """Shows the update popup and calls back with the user's choice."""

    def __init__(self, icon_name: str = APP_ID, parent: QObject | None = None,
                 use_notify_send: bool = True,
                 launcher: Callable[[str, list[str]], bool] | None = None) -> None:
        """``launcher(program, args)`` starts a detached process (tests pass a fake)."""
        super().__init__(parent)
        self._icon_name = icon_name
        self._launcher = launcher or (lambda prog, args: QProcess.startDetached(prog, args)[0])
        # Without notify-send: show messages some other way (the tray's balloon).
        self.fallback: Callable[[str, str, int], None] | None = None
        self._use_notify_send = use_notify_send and shutil.which("notify-send") is not None
        self._proc: QProcess | None = None
        self._spent: QProcess | None = None  # last finished notify-send, released on the next popup
        self._callback: Callable[[UpdatePromptResult], None] | None = None
        self._action_proc: QProcess | None = None  # notify_action's, next to the update popup
        self._text = ""
        self._default_days = 1
        self.muted = False  # a fake run: only log, never send anything to the desktop

    def is_showing(self) -> bool:
        return self._proc is not None

    @property
    def icon(self) -> str:
        return self._icon_name

    def notify(self, title: str, body: str, timeout_ms: int = 8000) -> None:
        """Every NV Guardian message other than the update popup."""
        log.info("message: %s: %s", title, body)
        if self.muted:
            return
        if self._use_notify_send and self._launcher(
                "notify-send", message_args(title, body, self._icon_name, timeout_ms)):
            return
        if self.fallback is not None:
            self.fallback(title, body, timeout_ms)

    def notify_action(self, title: str, body: str, label: str, callback: Callable[[], None],
                      urgent: bool = False, on_click: Callable[[], None] | None = None) -> None:
        """A message with one button. ``on_click``: for a click on the message itself, if
        that should do something else. ``urgent``: it stays until it's dealt with.
        Without notify-send it's a plain message."""
        self.close_action()
        if self.muted or not self._use_notify_send:
            self.notify(title, body)
            return
        log.info("message: %s: %s [%s]", title, body, label)
        proc = QProcess(self)
        proc.setProgram("notify-send")
        proc.setArguments(action_args(title, body, self._icon_name, label, urgent))
        done = {ACTION_OPEN: callback, ACTION_DETAILS: on_click or callback}
        proc.finished.connect(lambda code, _st: self._on_action_done(proc, code, title, body, done))
        # "finished" never comes if it can't start.
        proc.errorOccurred.connect(
            lambda err: self._on_action_done(proc, -1, title, body, done)
            if err == QProcess.ProcessError.FailedToStart else None)
        self._action_proc = proc
        proc.start()

    def _on_action_done(self, proc: QProcess, code: int, title: str, body: str,
                        callbacks: dict[str, Callable[[], None]]) -> None:
        if proc is not self._action_proc:
            return
        self._action_proc = None
        out = proc.readAllStandardOutput().data().decode("utf-8", "replace")
        self._retire(proc)
        if code != 0:
            log.warning("notify-send exited %s", code)
            if self.fallback is not None:
                self.fallback(title, body, 8000)
        else:
            callbacks.get(parse_notify_send_output(out), lambda: None)()

    def close_action(self) -> None:
        proc, self._action_proc = self._action_proc, None
        self._stop(proc)

    def show_update_available(self, text: str, default_snooze_days: int,
                              callback: Callable[[UpdatePromptResult], None]) -> None:
        self.close()
        self._text, self._default_days, self._callback = text, default_snooze_days, callback
        log.info("update popup: %s", text)
        if self.muted:
            return
        if self._use_notify_send:
            self._start_notify_send()
        else:
            self._deliver(UpdatePromptResult(ACTION_DETAILS))

    def close(self) -> None:
        proc, self._proc = self._proc, None
        self._stop(proc)

    def _stop(self, proc: QProcess | None) -> None:
        if proc is not None:
            proc.blockSignals(True)  # its result doesn't matter any more
            proc.kill()
            proc.waitForFinished(1000)
            self._retire(proc)

    def _retire(self, proc: QProcess) -> None:
        # Not deleteLater: PySide can crash on it (see ActionRunner._done).
        if self._spent is not None and self._spent is not proc:
            self._spent.setParent(None)
        self._spent = proc

    def _start_notify_send(self) -> None:
        proc = QProcess(self)
        proc.setProgram("notify-send")
        proc.setArguments(notify_send_args(self._text, self._default_days, self._icon_name))
        proc.finished.connect(lambda code, _st: self._on_notify_done(proc, code))
        proc.errorOccurred.connect(lambda err: self._on_notify_error(proc, err))
        self._proc = proc
        proc.start()

    def _on_notify_error(self, proc: QProcess, err: QProcess.ProcessError) -> None:
        if proc is self._proc and err == QProcess.ProcessError.FailedToStart:
            log.warning("notify-send failed to start; opening the Driver update page instead")
            self._proc = None
            self._retire(proc)
            self._deliver(UpdatePromptResult(ACTION_DETAILS))

    def _on_notify_done(self, proc: QProcess, code: int) -> None:
        if proc is not self._proc:
            return
        self._proc = None
        out = proc.readAllStandardOutput().data().decode("utf-8", "replace")
        self._retire(proc)
        if code != 0:
            log.warning("notify-send exited %s; opening the Driver update page instead", code)
            self._deliver(UpdatePromptResult(ACTION_DETAILS))
            return
        self.handle_action(parse_notify_send_output(out))

    def handle_action(self, action: str) -> None:
        """Turn a notification action into a result (tests call this directly)."""
        if action == ACTION_LATER:
            self._deliver(UpdatePromptResult(ACTION_LATER, self._default_days))
        else:
            self._deliver(UpdatePromptResult(action))

    def _deliver(self, result: UpdatePromptResult) -> None:
        if self._callback is not None:
            self._callback(result)
