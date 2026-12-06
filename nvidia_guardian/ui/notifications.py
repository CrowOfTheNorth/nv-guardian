"""Update popups.

Plasma's notification server supports action buttons, so the popup is a real
desktop notification sent with ``notify-send --action`` (libnotify). It runs
in a QProcess; ``notify-send`` waits for the click and prints the chosen
action's name, which becomes an ``UpdatePromptResult``.

Notifications only have flat buttons, so "Remind me later" in the popup
snoozes for the default from Settings; clicking the notification body opens
``UpdatePromptDialog``, which has the 1 day / 3 days / 1 week choice. When
``notify-send`` is missing or fails, the dialog is shown instead.

``NotificationManager`` (from the archive) is still the place the controller
calls; tests use it directly with a fake presenter.
"""

from __future__ import annotations

import logging
import shutil
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QObject, QProcess, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from nvidia_guardian.constants import APP_ID, APP_NAME, SNOOZE_CHOICES_DAYS

log = logging.getLogger(__name__)

ACTION_UPDATE = "update"
ACTION_LATER = "later"
ACTION_SKIP = "skip"
ACTION_DETAILS = "default"   # notification body clicked
ACTION_DISMISSED = ""        # closed without a choice

POPUP_TITLE = "NVIDIA driver update available"


@dataclass(frozen=True)
class UpdatePromptResult:
    action: str               # ACTION_UPDATE / ACTION_LATER / ACTION_SKIP / ACTION_DISMISSED
    snooze_days: int | None = None


def snooze_label(days: int) -> str:
    return "1 week" if days == 7 else f"{days} day" + ("" if days == 1 else "s")


def notify_send_args(text: str, default_snooze_days: int, icon: str) -> list[str]:
    return [
        "--app-name", APP_NAME,
        "--icon", icon,
        "--urgency", "normal",
        "--hint", f"string:desktop-entry:{APP_ID}",
        "--action", f"{ACTION_UPDATE}=Update now",
        "--action", f"{ACTION_LATER}=Remind me in {snooze_label(default_snooze_days)}",
        "--action", f"{ACTION_SKIP}=Skip this version",
        "--action", f"{ACTION_DETAILS}=Details",
        POPUP_TITLE,
        text,
    ]


def parse_notify_send_output(out: str) -> str:
    """notify-send prints the chosen action's name; nothing if dismissed."""
    for line in out.splitlines():
        name = line.strip()
        if name in (ACTION_UPDATE, ACTION_LATER, ACTION_SKIP, ACTION_DETAILS):
            return name
    return ACTION_DISMISSED


class UpdatePromptDialog(QDialog):
    """Fallback popup, and the "Details" view: all three choices plus the snooze length."""

    chosen = Signal(object)  # UpdatePromptResult

    def __init__(self, text: str, default_snooze_days: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(POPUP_TITLE)
        self.result_value: UpdatePromptResult | None = None
        layout = QVBoxLayout(self)
        self.text_label = QLabel(text)
        self.text_label.setWordWrap(True)
        layout.addWidget(self.text_label)

        layout.addWidget(QLabel("Remind me in:"))
        self._snooze_group = QButtonGroup(self)
        row = QHBoxLayout()
        for days in SNOOZE_CHOICES_DAYS:
            rb = QRadioButton(snooze_label(days))
            rb.setChecked(days == default_snooze_days)
            self._snooze_group.addButton(rb, days)
            row.addWidget(rb)
        row.addStretch()
        layout.addLayout(row)

        buttons = QHBoxLayout()
        self.update_button = QPushButton("Update now")
        self.later_button = QPushButton("Remind me later")
        self.skip_button = QPushButton("Skip this version")
        buttons.addWidget(self.skip_button)
        buttons.addStretch()
        buttons.addWidget(self.later_button)
        buttons.addWidget(self.update_button)
        layout.addLayout(buttons)
        self.update_button.setDefault(True)

        self.update_button.clicked.connect(lambda: self._choose(UpdatePromptResult(ACTION_UPDATE)))
        self.skip_button.clicked.connect(lambda: self._choose(UpdatePromptResult(ACTION_SKIP)))
        self.later_button.clicked.connect(
            lambda: self._choose(UpdatePromptResult(ACTION_LATER, self.snooze_days())))

    def snooze_days(self) -> int:
        days = self._snooze_group.checkedId()
        return days if days in SNOOZE_CHOICES_DAYS else SNOOZE_CHOICES_DAYS[0]

    def set_snooze_days(self, days: int) -> None:
        button = self._snooze_group.button(days)
        if button is not None:
            button.setChecked(True)

    def _choose(self, result: UpdatePromptResult) -> None:
        self.result_value = result
        self.chosen.emit(result)
        self.accept()

    def reject(self) -> None:  # window closed: treat as "not now", no snooze
        if self.result_value is None:
            self.result_value = UpdatePromptResult(ACTION_DISMISSED)
            self.chosen.emit(self.result_value)
        super().reject()


class NotificationManager(QObject):
    """Shows the update popup and calls back with the user's choice."""

    def __init__(self, icon_name: str = APP_ID, parent: QObject | None = None,
                 use_notify_send: bool = True) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
        self._use_notify_send = use_notify_send and shutil.which("notify-send") is not None
        self._proc: QProcess | None = None
        self._spent: QProcess | None = None  # last finished notify-send, released on the next popup
        self._dialog: UpdatePromptDialog | None = None
        self._callback: Callable[[UpdatePromptResult], None] | None = None
        self._text = ""
        self._default_days = 1

    @property
    def dialog(self) -> UpdatePromptDialog | None:
        return self._dialog

    def is_showing(self) -> bool:
        return self._proc is not None or (self._dialog is not None and self._dialog.isVisible())

    def show_update_available(self, text: str, default_snooze_days: int,
                              callback: Callable[[UpdatePromptResult], None]) -> None:
        self.close()
        self._text, self._default_days, self._callback = text, default_snooze_days, callback
        log.info("update popup: %s", text)
        if self._use_notify_send:
            self._start_notify_send()
        else:
            self.show_dialog()

    def show_dialog(self) -> None:
        self._dialog = UpdatePromptDialog(self._text, self._default_days)
        self._dialog.chosen.connect(self._deliver)
        self._dialog.show()
        self._dialog.raise_()
        self._dialog.activateWindow()

    def close(self) -> None:
        proc, self._proc = self._proc, None
        if proc is not None:
            proc.finished.disconnect()
            proc.errorOccurred.disconnect()
            proc.kill()
            proc.waitForFinished(1000)
            self._retire(proc)
        if self._dialog is not None:
            self._dialog.chosen.disconnect()
            self._dialog.close()
            self._dialog = None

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
            log.warning("notify-send failed to start; showing the update dialog instead")
            self._proc = None
            self._retire(proc)
            self.show_dialog()

    def _on_notify_done(self, proc: QProcess, code: int) -> None:
        if proc is not self._proc:
            return
        self._proc = None
        out = proc.readAllStandardOutput().data().decode("utf-8", "replace")
        self._retire(proc)
        if code != 0:
            log.warning("notify-send exited %s; showing the update dialog instead", code)
            self.show_dialog()
            return
        self.handle_action(parse_notify_send_output(out))

    def handle_action(self, action: str) -> None:
        """Turn a notification action into a result (tests call this directly)."""
        if action == ACTION_DETAILS:
            self.show_dialog()
        elif action == ACTION_LATER:
            self._deliver(UpdatePromptResult(ACTION_LATER, self._default_days))
        else:
            self._deliver(UpdatePromptResult(action))

    def _deliver(self, result: UpdatePromptResult) -> None:
        self._dialog = None
        if self._callback is not None:
            self._callback(result)
