# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Game compatibility and Settings pages of the main window.

Game compatibility shows ``nv-guardian-cli check --json`` in plain words; the
technical names, the backend's own messages and the commands that fix each
item are only under "Show details". "Open setup assistant" goes to the
Setup page.

Settings apply as soon as they change, like other KDE apps: there is no Save
button. Choices that need root (the daily update check, going back to the
RPM Fusion driver, removing fortnite-on-linux or nvidia-flatpak-sync) ask for
the password through the controller, and the page shows the real state again
afterwards. "Uninstall NV Guardian…" opens the Uninstall page; a small
"Support development" link sits at the very bottom.
"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from nv_guardian.backend import Progress
from nv_guardian.constants import APP_NAME, SNOOZE_CHOICES_DAYS
from nv_guardian.models import CheckResult, StatusInfo
from nv_guardian.settings import Settings
from nv_guardian.snapshot import CHECK_NAMES, CHECK_PROBLEMS, CHECK_TECHNICAL, NO_CHECK
from nv_guardian.ui.log_view import LogView
from nv_guardian.ui.main_window import bold_font, card, page_title
from nv_guardian.ui.notifications import snooze_label
from nv_guardian.ui.preview_card import PreviewCard
from nv_guardian.ui.resources import status_colour
from nv_guardian.uninstall import DRIVER_RPMFUSION, NO_RPMFUSION_TEXT, RPMFUSION_OFF_TEXT, Preview

_MARK = {"pass": "✔", "warn": "⚠", "fail": "✘"}


def _details_toggle(target: QWidget) -> QToolButton:
    """A "Show details" / "Hide details" button for ``target`` (hidden at first)."""
    button = QToolButton()
    button.setCheckable(True)
    button.setAutoRaise(True)

    def apply(visible: bool) -> None:
        target.setVisible(visible)
        button.setText("Hide details" if visible else "Show details")

    button.toggled.connect(apply)
    apply(False)
    return button


def _note(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    return label


TEST_COMPUTER_CHECKS = ("None of these checks failed, but this is a test computer without an NVIDIA "
                        "card: the driver isn't running, so games can't be tried here.")
CHECKING = "Checking…"
CHECK_AGAIN_FAILED = "The check didn't work."
FLATPAK_FIX_TEXT = ("Flatpak games (Steam, Heroic…) need a graphics runtime from Flathub "
                    "that matches your NVIDIA driver. NV Guardian can install it now.")
FLATPAK_WORKING = "Installing the matching graphics runtime…"
FLATPAK_DONE = "The Flatpak graphics runtime now matches your driver."
FLATPAK_FAILED = ("Couldn't install the matching graphics runtime. Flathub may not have "
                  "published it yet; try again later. Copy diagnostics in Settings for the details.")


class CompatibilityPage(QWidget):
    """Plain-language pass/fail list for anti-cheat games."""

    setup_requested = Signal()
    recheck_requested = Signal()
    flatpak_fix_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        layout.addWidget(page_title("Game compatibility check"))
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setFont(bold_font(self.summary))
        layout.addWidget(self.summary)

        box, self._list_layout = card()
        self._list_layout.setSpacing(4)
        layout.addWidget(box)
        self._rows: list[tuple[str, str]] = []

        # Flatpak graphics runtime out of step: fixable here, no setup needed.
        self.flatpak_box, fl = card()
        fl.addWidget(_note(FLATPAK_FIX_TEXT))
        row = QHBoxLayout()
        self.flatpak_button = QPushButton("Fix now")
        self.flatpak_button.clicked.connect(lambda: self.flatpak_fix_requested.emit())
        self.flatpak_status = _note()
        row.addWidget(self.flatpak_button)
        row.addWidget(self.flatpak_status, 1)
        fl.addLayout(row)
        self.flatpak_box.setVisible(False)
        layout.addWidget(self.flatpak_box)

        self.setup_note = _note("The setup assistant walks you through fixing anything marked ✘.")
        layout.addWidget(self.setup_note)
        buttons = QHBoxLayout()
        self.recheck_button = QPushButton("Check again")
        self.recheck_button.clicked.connect(self._on_recheck)
        self.setup_button = QPushButton("Open setup assistant")
        self.setup_button.clicked.connect(self.setup_requested.emit)
        buttons.addWidget(self.recheck_button)
        buttons.addWidget(self.setup_button)
        self.checked_label = QLabel()
        buttons.addWidget(self.checked_label)
        buttons.addStretch()
        layout.addLayout(buttons)

        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setFixedHeight(220)
        self.details_button = _details_toggle(self.details)
        layout.addWidget(self.details_button, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.details)

    def _on_recheck(self) -> None:
        self.recheck_button.setEnabled(False)
        self.checked_label.setText(CHECKING)
        self.recheck_requested.emit()

    def checked(self, ok: bool, when: datetime | None = None) -> None:
        """A check finished (also one that ran by itself)."""
        self.recheck_button.setEnabled(True)
        self.checked_label.setText(f"Checked at {when or datetime.now():%H:%M:%S}" if ok else CHECK_AGAIN_FAILED)

    def _clear_rows(self) -> None:
        while self._list_layout.count():
            item = self._list_layout.takeAt(0)
            if item.widget() is not None:
                item.widget().setParent(None)
        self._rows = []

    def set_flatpak_status(self, text: str, busy: bool = False) -> None:
        self.flatpak_status.setText(text)
        self.flatpak_button.setEnabled(not busy)
        if text:
            self.flatpak_box.setVisible(True)

    def show_check(self, check: CheckResult | None, test_computer: bool = False) -> None:
        """``test_computer``: no NVIDIA card or running driver, so never "ready"."""
        self._clear_rows()
        self.details.clear()
        all_pass = check is not None and check.overall == "pass"
        self.setup_button.setVisible(not all_pass)
        self.setup_note.setVisible(not all_pass)
        flatpak = next((i for i in check.items if i.id == "flatpak_runtime"), None) if check else None
        self.flatpak_box.setVisible((flatpak is not None and flatpak.status != "pass")
                                    or bool(self.flatpak_status.text()))
        if check is None:
            self.summary.setText(NO_CHECK)
            return
        overall = {"pass": "Ready for anti-cheat games.",
                   "warn": "Ready for anti-cheat games, with warnings.",
                   "fail": "Not ready yet: fix the items marked ✘."}.get(check.overall or "", NO_CHECK)
        if test_computer and check.overall in ("pass", "warn"):
            overall = TEST_COMPUTER_CHECKS
        self.summary.setText(overall)
        for item in check.items:
            name = CHECK_NAMES.get(item.id, item.id)
            if item.status == "fail":
                name = CHECK_PROBLEMS.get(item.id, name)
            mark = _MARK.get(item.status, "?")
            colour = status_colour(item.status) if item.status in _MARK else None
            shown = f'<span style="color:{colour}">{mark}</span>' if colour else mark
            row = QLabel(f"{shown}&nbsp;&nbsp;{name}")
            row.setWordWrap(True)
            self._list_layout.addWidget(row)
            self._rows.append((item.status, name))
            technical = CHECK_TECHNICAL.get(item.id, item.id)
            self.details.appendPlainText(f"{mark} {technical} [{item.id}]: {item.message}")
            if item.fix_hint:
                self.details.appendPlainText(f"    fix: {item.fix_hint}")

    def lines(self) -> list[str]:
        return [f"{_MARK.get(status, '?')}  {name}" for status, name in self._rows]


# ---- Settings ------------------------------------------------------------------------

TIMER_LABEL = "Check for driver updates every day"
TIMER_NOTE = "Runs in the background once a day and only checks; it never installs anything."
TIMER_MISSING = ("The daily check isn't installed on this computer, so it can't be "
                 "turned on here.")
TIMER_UNKNOWN = "Couldn't read whether the daily check is on."
WAITING = "Waiting for your password…"
CANCELLED = "The password prompt was cancelled, so nothing was changed."

OLD_TOOL_TITLE = "Remove the old fortnite-on-linux tool?"
OLD_TOOL_TEXT = ("NV Guardian has taken over from fortnite-on-linux, and its settings are "
                 "already backed up. Its program and background timer are still installed, "
                 "switched off. Removing them deletes only those files.")
OLD_TOOL_BUTTON = "Remove fortnite-on-linux"
OLD_TOOL_DONE = "fortnite-on-linux was removed."

OLD_FLATPAK_TITLE = "Remove the old nvidia-flatpak-sync tool?"
OLD_FLATPAK_TEXT = ("NV Guardian now keeps the Flatpak graphics runtime in step with your "
                    "driver, and nvidia-flatpak-sync's settings are already backed up. Its "
                    "program, service and log are still installed, switched off. Removing them "
                    "deletes only those files.")
OLD_FLATPAK_BUTTON = "Remove nvidia-flatpak-sync"
OLD_FLATPAK_DONE = "nvidia-flatpak-sync was removed."
TAKE_OVER_FLATPAK_TITLE = "Let NV Guardian take over from nvidia-flatpak-sync?"
TAKE_OVER_FLATPAK_TEXT = ("nvidia-flatpak-sync is still keeping the Flatpak graphics runtime in "
                          "step with your driver. NV Guardian does this too now, so only one of "
                          "them should. Taking over switches nvidia-flatpak-sync off and keeps a "
                          "copy of its settings; your Flatpak runtimes aren't touched.")
TAKE_OVER_FLATPAK_BUTTON = "Take over"

UNINSTALL_TEXT = ("Puts a driver back (RPM Fusion's, or the open-source nouveau driver) and "
                  "removes NV Guardian. You'll see a summary before anything changes.")
SUPPORT_LINK = '<a href="support">Support development</a>'


TEMPERATURE_TITLE = "GPU temperature"
TEMPERATURE_TEXT = "Show it on the tray icon, with an optional alert when the card gets too hot."
TEMPERATURE_MISSING = "Not available right now: it needs the NVIDIA driver to be running."
TEMPERATURE_BUTTON = "GPU temperature…"

DIAG_TEXT = ("Copies the driver status, the game compatibility check, the last update "
             "check and recent NV Guardian log lines, to paste into a bug report.")
DIAG_DONE = "Copied to the clipboard."

RESTORE_TITLE = "Go back to the RPM Fusion driver"
RESTORE_TEXT = ("Puts back the RPM Fusion NVIDIA driver that NV Guardian replaced, and lets "
                "kernel and driver updates come through normal system updates again.")
RESTORE_WARNING = ("Anti-cheat games such as Fortnite will stop working: they refuse to run "
                   "with the RPM Fusion driver.")
RESTORE_CONFIRM = "I understand that anti-cheat games will stop working"
RESTORE_PASSWORD_TEXT = (
    "Your computer may have to trust RPM Fusion's driver again. If it does, a blue screen "
    "appears when it restarts and asks for a one-time password. Choose one now.")
RESTORE_BUTTON = "Restore RPM Fusion driver"
RESTORE_WORKING = "Restoring the RPM Fusion driver… This can take several minutes."
RESTORE_DONE = "The RPM Fusion driver is back. Restart your computer to start using it."
RESTORE_DONE_KEY = ("When your computer restarts, a blue screen appears before Fedora. "
                    "Follow these steps there:")
RESTORE_FAILED = "The RPM Fusion driver couldn't be restored. The details below show what happened."


class SettingsPage(QWidget):
    """``load`` refills the page from settings; every change is reported at once."""

    changed = Signal()                       # notifications / snooze / autostart / colors / skip
    timer_requested = Signal(bool)           # turn the daily check on (True) or off
    preview_requested = Signal(str)          # what else goes with the driver? (restore)
    restore_requested = Signal(bytes)        # the one-time password line, for stdin
    remove_old_tool_requested = Signal()
    remove_old_flatpak_requested = Signal()
    uninstall_requested = Signal()
    temperature_requested = Signal()
    support_requested = Signal()
    diagnostics_requested = Signal()
    reboot_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        layout.addWidget(page_title("Settings"))
        self.error_label = _note()
        self.error_label.setVisible(False)
        layout.addWidget(self.error_label)

        # Notifications and start-up.
        box, bl = card()
        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        self.notifications = QCheckBox("Show a popup when a driver update is available")
        self.snooze = QComboBox()
        for days in SNOOZE_CHOICES_DAYS:
            self.snooze.addItem(snooze_label(days), days)
        self.autostart = QCheckBox(f"Start {APP_NAME} when I sign in")
        form.addRow(self.notifications)
        form.addRow("“Remind me later” default:", self.snooze)
        form.addRow(self.autostart)
        self.system_colors = QCheckBox("Use my system colors")
        form.addRow(self.system_colors)
        bl.addLayout(form)
        layout.addWidget(box)
        # clicked / activated fire only for the user's own changes, not for load().
        self.notifications.clicked.connect(lambda _on: self.changed.emit())
        self.autostart.clicked.connect(lambda _on: self.changed.emit())
        self.system_colors.clicked.connect(lambda _on: self.changed.emit())
        self.snooze.activated.connect(lambda _index: self.changed.emit())

        # GPU temperature (its own page).
        box, tl = card()
        title = _note(TEMPERATURE_TITLE)
        title.setFont(bold_font(title))
        tl.addWidget(title)
        self.temperature_note = _note()
        tl.addWidget(self.temperature_note)
        row = QHBoxLayout()
        self.temperature_button = QPushButton(TEMPERATURE_BUTTON)
        self.temperature_button.clicked.connect(lambda: self.temperature_requested.emit())
        self.temperature_state = QLabel()
        row.addWidget(self.temperature_button)
        row.addStretch(1)
        row.addWidget(self.temperature_state)
        tl.addLayout(row)
        layout.addWidget(box)
        self.show_temperature(False, False)

        # Driver updates.
        box, ul = card()
        self.timer = QCheckBox(TIMER_LABEL)
        self.timer.clicked.connect(lambda on: self.timer_requested.emit(bool(on)))
        self.timer_note = _note(TIMER_NOTE)
        self._timer_message = ""
        ul.addWidget(self.timer)
        ul.addWidget(self.timer_note)
        row = QHBoxLayout()
        self.skipped_label = _note()
        self.clear_skip = QPushButton("Forget skipped version")
        self.clear_skip.clicked.connect(self._on_clear_skip)
        row.addWidget(self.skipped_label, 1)
        row.addWidget(self.clear_skip)
        ul.addLayout(row)
        layout.addWidget(box)
        self._clear_skip_requested = False

        # fortnite-on-linux leftovers (only after NV Guardian took over).
        self.old_tool_card, ol = card()
        title = _note(OLD_TOOL_TITLE)
        title.setFont(bold_font(title))
        ol.addWidget(title)
        ol.addWidget(_note(OLD_TOOL_TEXT))
        self.old_tool_button = QPushButton(OLD_TOOL_BUTTON)
        self.old_tool_button.clicked.connect(lambda: self.remove_old_tool_requested.emit())
        ol.addWidget(self.old_tool_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.old_tool_status = _note()
        self.old_tool_status.setVisible(False)
        ol.addWidget(self.old_tool_status)
        self.old_tool_card.setVisible(False)
        layout.addWidget(self.old_tool_card)

        # nvidia-flatpak-sync leftovers (likewise).
        self.old_flatpak_card, fl = card()
        self.old_flatpak_title = _note(OLD_FLATPAK_TITLE)
        self.old_flatpak_title.setFont(bold_font(self.old_flatpak_title))
        fl.addWidget(self.old_flatpak_title)
        self.old_flatpak_text = _note(OLD_FLATPAK_TEXT)
        fl.addWidget(self.old_flatpak_text)
        self.old_flatpak_button = QPushButton(OLD_FLATPAK_BUTTON)
        self.old_flatpak_button.clicked.connect(lambda: self.remove_old_flatpak_requested.emit())
        fl.addWidget(self.old_flatpak_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.old_flatpak_status = _note()
        self.old_flatpak_status.setVisible(False)
        fl.addWidget(self.old_flatpak_status)
        self.old_flatpak_card.setVisible(False)
        layout.addWidget(self.old_flatpak_card)

        # Troubleshooting.
        box, dl = card()
        dl.addWidget(_note(DIAG_TEXT))
        row = QHBoxLayout()
        self.diag_button = QPushButton("Copy diagnostics")
        self.diag_button.clicked.connect(lambda: self.diagnostics_requested.emit())
        self.diag_status = QLabel()
        row.addWidget(self.diag_button)
        row.addWidget(self.diag_status, 1)
        dl.addLayout(row)
        layout.addWidget(box)

        # Going back to RPM Fusion.
        self.restore_card, rl = card()
        title = _note(RESTORE_TITLE)
        title.setFont(bold_font(title))
        rl.addWidget(title)
        rl.addWidget(_note(RESTORE_TEXT))
        self.restore_open_button = QPushButton(RESTORE_BUTTON + "…")
        self.restore_open_button.clicked.connect(lambda: self.show_restore_panel(True))
        self.rpmfusion_off = _note(RPMFUSION_OFF_TEXT)
        self.rpmfusion_off.setOpenExternalLinks(True)
        self.rpmfusion_off.setVisible(False)
        rl.addWidget(self.rpmfusion_off)
        rl.addWidget(self.restore_open_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.restore_panel = self._build_restore_panel()
        rl.addWidget(self.restore_panel)
        self.restore_card.setVisible(False)
        layout.addWidget(self.restore_card)
        self.show_restore_panel(False)

        # Uninstalling (its own page).
        box, xl = card()
        title = _note("Uninstall NV Guardian")
        title.setFont(bold_font(title))
        xl.addWidget(title)
        xl.addWidget(_note(UNINSTALL_TEXT))
        self.uninstall_button = QPushButton("Uninstall NV Guardian…")
        self.uninstall_button.clicked.connect(lambda: self.uninstall_requested.emit())
        xl.addWidget(self.uninstall_button, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(box)

        # A small link at the very bottom.
        self.support_link = QLabel(SUPPORT_LINK)
        self.support_link.setTextFormat(Qt.TextFormat.RichText)
        self.support_link.linkActivated.connect(lambda _url: self.support_requested.emit())
        layout.addWidget(self.support_link, alignment=Qt.AlignmentFlag.AlignRight)

    def _build_restore_panel(self) -> QWidget:
        from nv_guardian.ui.setup_assistant import PASSWORD_MAX, PASSWORD_WARNING

        panel = QWidget()
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(0, 4, 0, 0)
        pl.setSpacing(8)
        self.restore_warning = _note(f"⚠ {RESTORE_WARNING}")
        self.restore_warning.setFont(bold_font(self.restore_warning))
        pl.addWidget(self.restore_warning)
        self.restore_preview = PreviewCard("Cancel")
        pl.addWidget(self.restore_preview)
        self.restore_confirm = QCheckBox(RESTORE_CONFIRM)
        self.restore_confirm.toggled.connect(self._update_restore_button)
        pl.addWidget(self.restore_confirm)
        pl.addWidget(_note(RESTORE_PASSWORD_TEXT))
        self.restore_fields = (QLineEdit(), QLineEdit())
        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        for label, f in zip(("One-time password:", "Type it again:"), self.restore_fields):
            f.setEchoMode(QLineEdit.EchoMode.Password)
            f.setMaxLength(PASSWORD_MAX + 1)
            form.addRow(label, f)
        pl.addLayout(form)
        pl.addWidget(_note(PASSWORD_WARNING))
        buttons = QHBoxLayout()
        self.restore_cancel = QPushButton("Cancel")
        self.restore_cancel.clicked.connect(lambda: self.show_restore_panel(False))
        self.restore_button = QPushButton(RESTORE_BUTTON)
        self.restore_button.clicked.connect(self._on_restore)
        self.reboot_button = QPushButton("Restart now")
        self.reboot_button.setDefault(True)
        self.reboot_button.clicked.connect(lambda: self.reboot_requested.emit())
        self.reboot_button.setVisible(False)
        buttons.addWidget(self.restore_cancel)
        buttons.addWidget(self.restore_button)
        buttons.addWidget(self.reboot_button)
        buttons.addStretch()
        pl.addLayout(buttons)
        self.restore_status = _note()
        self.restore_status.setOpenExternalLinks(True)
        self.restore_status.setFont(bold_font(self.restore_status))
        self.restore_status.setVisible(False)
        pl.addWidget(self.restore_status)
        self.restore_steps = _note()
        self.restore_steps.setVisible(False)
        pl.addWidget(self.restore_steps)
        self.restore_output = LogView()
        self.restore_output.setFixedHeight(180)
        self.restore_details_button = _details_toggle(self.restore_output)
        pl.addWidget(self.restore_details_button, alignment=Qt.AlignmentFlag.AlignLeft)
        pl.addWidget(self.restore_output)
        return panel

    # ---- filling the page ------------------------------------------------------------

    def load(self, settings: Settings, autostart: bool) -> None:
        self.notifications.setChecked(settings.notifications_enabled)
        self.snooze.setCurrentIndex(max(0, self.snooze.findData(settings.default_snooze_days)))
        self.autostart.setChecked(autostart)
        self.system_colors.setChecked(settings.use_system_colors)
        self.skipped_label.setText(
            f"Skipped: NVIDIA {settings.skipped_driver}" if settings.skipped_driver
            else "No skipped version.")
        self.clear_skip.setEnabled(settings.skipped_driver is not None)
        self._clear_skip_requested = False

    def show_status(self, status: StatusInfo | None, *, busy: bool = False,
                    offer_old_tool: bool = False, offer_old_flatpak: bool = False,
                    can_restore: bool = False) -> None:
        """The parts that come from the system: daily check, fortnite-on-linux, restore."""
        state = status.check_timer if status is not None else None
        self.timer.setChecked(state == "enabled")
        self.timer.setEnabled(not busy and state in ("enabled", "disabled"))
        default = {"enabled": TIMER_NOTE, "disabled": TIMER_NOTE,
                   "not installed": TIMER_MISSING}.get(state or "", TIMER_UNKNOWN)
        self.timer_note.setText(self._timer_message or default)
        self.old_tool_card.setVisible(offer_old_tool or not self.old_tool_status.isHidden())
        self.old_tool_button.setEnabled(not busy and offer_old_tool)
        self.old_flatpak_card.setVisible(offer_old_flatpak
                                         or not self.old_flatpak_status.isHidden())
        self.old_flatpak_button.setEnabled(not busy and offer_old_flatpak)
        self.uninstall_button.setEnabled(not busy)
        self.restore_card.setVisible(can_restore or not self.restore_panel.isHidden())
        self._busy = busy
        self._rpmfusion_off = status is not None and status.rpmfusion_enabled is False
        self.restore_open_button.setEnabled(not busy and not self._rpmfusion_off)
        self.rpmfusion_off.setVisible(self._rpmfusion_off)
        self._update_restore_button()

    def show_temperature(self, available: bool, on: bool) -> None:
        self.temperature_button.setEnabled(available)
        self.temperature_note.setText(TEMPERATURE_TEXT if available else TEMPERATURE_MISSING)
        self.temperature_state.setText(("On" if on else "Off") if available else "")

    def show_error(self, text: str) -> None:
        self.error_label.setText(text)
        self.error_label.setVisible(bool(text))

    def set_timer_waiting(self) -> None:
        self.timer.setEnabled(False)
        self._timer_message = WAITING
        self.timer_note.setText(WAITING)

    def set_timer_result(self, text: str) -> None:
        """After the action: a note if it didn't work ("" = none). The checkbox
        itself always follows the system (``show_status``)."""
        self._timer_message = text
        if text:
            self.timer_note.setText(text)

    def set_old_tool_status(self, text: str) -> None:
        self.old_tool_status.setText(text)
        self.old_tool_status.setVisible(bool(text))

    def set_old_flatpak_mode(self, mode: str) -> None:
        """``take-over`` (its dnf hook is still active) or ``remove``."""
        take = mode == "take-over"
        self.old_flatpak_title.setText(TAKE_OVER_FLATPAK_TITLE if take else OLD_FLATPAK_TITLE)
        self.old_flatpak_text.setText(TAKE_OVER_FLATPAK_TEXT if take else OLD_FLATPAK_TEXT)
        self.old_flatpak_button.setText(TAKE_OVER_FLATPAK_BUTTON if take else OLD_FLATPAK_BUTTON)

    def set_old_flatpak_status(self, text: str) -> None:
        self.old_flatpak_status.setText(text)
        self.old_flatpak_status.setVisible(bool(text))

    def set_diagnostics_status(self, text: str) -> None:
        self.diag_status.setText(text)

    def _on_clear_skip(self) -> None:
        self._clear_skip_requested = True
        self.skipped_label.setText("No skipped version.")
        self.clear_skip.setEnabled(False)
        self.changed.emit()

    def apply_to(self, settings: Settings) -> bool:
        """Copy the choices into ``settings``; returns the autostart choice."""
        settings.notifications_enabled = self.notifications.isChecked()
        settings.default_snooze_days = int(self.snooze.currentData())
        settings.use_system_colors = self.system_colors.isChecked()
        if self._clear_skip_requested:
            settings.clear_skip()
            self._clear_skip_requested = False
        return self.autostart.isChecked()

    # ---- restore ------------------------------------------------------------------------

    def show_restore_panel(self, visible: bool) -> None:
        self.restore_panel.setVisible(visible)
        self.restore_open_button.setVisible(not visible)
        if visible:
            self.restore_confirm.setChecked(False)
            self.restore_status.setVisible(False)
            self.restore_steps.setVisible(False)
            self.reboot_button.setVisible(False)
            self.restore_button.setVisible(True)
            self.restore_button.setText(RESTORE_BUTTON)
            self.restore_cancel.setText("Cancel")
            self.restore_output.clear()
            self.restore_details_button.setChecked(False)
            # As on the Uninstall page: not before the user has seen what else would go.
            self.restore_preview.start()
        for f in self.restore_fields:
            f.clear()
        self._update_restore_button()
        if visible:
            self.preview_requested.emit(DRIVER_RPMFUSION)

    def set_preview(self, preview: Preview) -> None:
        if not self.restore_preview.ready():
            self.restore_preview.set_preview(preview)
            self._update_restore_button()

    def _update_restore_button(self, *_args) -> None:
        busy = getattr(self, "_busy", False)
        self.restore_button.setEnabled(self.restore_confirm.isChecked() and not busy
                                       and not getattr(self, "_rpmfusion_off", False)
                                       and self.restore_preview.ready())
        for w in (self.restore_confirm, self.restore_cancel, *self.restore_fields):
            w.setEnabled(not busy)

    def _set_restore_status(self, text: str) -> None:
        self.restore_status.setText(text)
        self.restore_status.setVisible(bool(text))

    def _on_restore(self) -> None:
        from nv_guardian.ui.setup_assistant import password_problem

        first, second = (f.text() for f in self.restore_fields)
        problem = password_problem(first, second)
        if problem:
            self._set_restore_status(problem)
            return
        stdin = (first + "\n").encode("ascii")
        for f in self.restore_fields:
            f.clear()
        self.restore_output.clear()
        self.restore_output.follow()
        self.restore_steps.setVisible(False)
        self._set_restore_status(WAITING)
        self.restore_requested.emit(stdin)

    def restore_output_line(self, line: str) -> None:
        self.restore_output.append_line(line)
        if self.restore_status.text() == WAITING:
            self._set_restore_status(RESTORE_WORKING)

    def restore_progress(self, p: Progress) -> None:
        if not p.skipped:
            self._set_restore_status(f"{RESTORE_WORKING}\n{p.message}…")

    def restore_finished(self, result: str, key_queued: bool = False,
                         text: str | None = None) -> None:
        """``result``: ok, cancelled or failed (``text``: why, if that's known)."""
        from nv_guardian.ui.setup_assistant import GUIDE_STEPS

        if result == "ok":
            self._set_restore_status(RESTORE_DONE)
            if key_queued:
                steps = "\n".join(f"{n}. {s}" for n, s in enumerate(GUIDE_STEPS["enroll"], 1))
                self.restore_steps.setText(f"{RESTORE_DONE_KEY}\n{steps}")
                self.restore_steps.setVisible(True)
            self.restore_button.setVisible(False)
            self.restore_cancel.setText("Close")
            self.reboot_button.setVisible(True)
            return
        self.restore_cancel.setText("Cancel")
        if result == "cancelled":
            self._set_restore_status(CANCELLED)
        else:
            self._set_restore_status(text or RESTORE_FAILED)
            self.restore_details_button.setChecked(text != NO_RPMFUSION_TEXT)
            self.restore_button.setText("Try again")
